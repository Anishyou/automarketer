"""The worker loop (FR-K1, NFR-R3): one job at a time; scale comes from more processes."""

import asyncio
import os
import secrets
import socket
import time
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from typing import Any

import sentry_sdk
import structlog
from opentelemetry.trace import SpanKind
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core import tracing
from app.core.errors import AppError
from app.domain.jobs import Job, JobStatus
from app.services.quotas import QUOTA_EXCEEDED
from app.workers.handlers import HANDLERS, Handler
from app.workers.queue import JobCancelled, JobContext, JobQueue

log = structlog.get_logger()

UNKNOWN_TYPE = {"code": "unknown_job_type", "message": "No handler is registered for this type."}


def error_of(exc: Exception) -> dict[str, str]:
    # The class name only: exception text can carry secrets (as in app/api/health.py).
    if isinstance(exc, AppError):
        return {"code": exc.code, "message": exc.message}
    return {"code": "job_failed", "message": type(exc).__name__}


class Worker:
    def __init__(
        self,
        engine: AsyncEngine,
        *,
        handlers: Mapping[str, Handler] = HANDLERS,
        worker_id: str | None = None,
        visibility_timeout: float = 300,
        poll_interval: float = 1.0,
        tick: Callable[[AsyncEngine], Awaitable[dict[str, int]]] | None = None,
        tick_interval: float = 30,
    ) -> None:
        self.engine = engine
        self.handlers = handlers
        self.worker_id = worker_id or f"{socket.gethostname()}:{os.getpid()}:{secrets.token_hex(3)}"
        self.visibility_timeout = visibility_timeout
        self.poll_interval = poll_interval
        self.tick, self.tick_interval = tick, tick_interval
        self.queue = JobQueue(engine, self.worker_id, visibility_timeout)
        self._stopping = asyncio.Event()

    def stop(self) -> None:
        """Claim nothing new; run() returns once the in-flight job is finished."""
        if not self._stopping.is_set():
            log.info("worker_stopping", worker_id=self.worker_id)
        self._stopping.set()

    async def run(self) -> None:
        log.info("worker_started", worker_id=self.worker_id)
        # Its own task, so a long job never delays scheduling (FR-H3).
        ticker = asyncio.create_task(self._tick_loop()) if self.tick else None
        try:
            while not self._stopping.is_set():
                if not await self.run_once():
                    await self._wait(self.poll_interval)
        finally:
            if ticker is not None:
                ticker.cancel()
                await asyncio.gather(ticker, return_exceptions=True)
        log.info("worker_stopped", worker_id=self.worker_id)

    async def _wait(self, seconds: float) -> None:
        """Sleeps `seconds`, or less once stop() was called."""
        with suppress(TimeoutError):
            await asyncio.wait_for(self._stopping.wait(), seconds)

    async def _tick_loop(self) -> None:
        assert self.tick is not None
        while not self._stopping.is_set():
            try:
                await self.tick(self.engine)
            except Exception as exc:
                log.error("scheduler_tick_failed", error=type(exc).__name__)
            await self._wait(self.tick_interval)

    async def run_once(self) -> bool:
        """Claims and fully processes at most one job; True if there was one."""
        job = await self.queue.claim()
        if job is None:
            return False
        started = time.monotonic()
        fields: dict[str, Any] = {
            "job_id": str(job.id),
            "job_type": job.type,
            "workspace_id": str(job.workspace_id),
            "attempt": job.attempts,
            "worker_id": self.worker_id,
        }
        if job.status is not JobStatus.running:  # an expired lease that may not run again
            self._log_end(job.status, fields, started, job.error)
            return True
        handler = self.handlers.get(job.type)
        if handler is None:
            ended = await self.queue.finish(job.id, JobStatus.dead, error=UNKNOWN_TYPE)
            self._log_end(JobStatus.dead if ended else None, fields, started, UNKNOWN_TYPE)
            return True
        # The trace of whoever queued it; a job the scheduler queued starts its own.
        with (
            tracing.span(
                f"job {job.type}",
                SpanKind.CONSUMER,
                root=True,
                parent=job.trace_parent,
                **{k: fields[k] for k in ("job_id", "job_type", "workspace_id", "attempt")},
            ) as current,
            structlog.contextvars.bound_contextvars(trace_id=tracing.trace_id(current)),
        ):
            log.info("job_started", **fields)
            error = await self._process(job, handler, fields, started)
            if error is not None:
                tracing.fail(current, error["code"])
        return True

    async def _process(
        self, job: Job, handler: Handler, fields: dict[str, Any], started: float
    ) -> dict[str, str] | None:
        """Runs and ends the job; the error it failed with, if it did."""
        ctx = JobContext(job.id, job.workspace_id, job.attempts, self.queue)
        error: dict[str, str] | None = None
        beat = asyncio.create_task(self._heartbeat(job, fields))
        try:
            try:
                result = await handler(ctx, job.payload)
            finally:
                # Stopped before the final write, so it can't report that write as a lost lease.
                beat.cancel()
                await asyncio.gather(beat, return_exceptions=True)
        except JobCancelled:
            ok = await self.queue.finish(job.id, JobStatus.cancelled)
            status: JobStatus | None = JobStatus.cancelled if ok else None
        except Exception as exc:
            if not isinstance(exc, AppError):  # AppError is an expected failure with a code
                tags = {k: fields[k] for k in ("job_id", "job_type", "workspace_id")}
                sentry_sdk.capture_exception(exc, tags=tags)
            error = error_of(exc)
            # A daily cap (FR-L3) cannot clear on a retry within minutes, so the job ends now.
            retry = not (isinstance(exc, AppError) and exc.code == QUOTA_EXCEEDED)
            status = await self.queue.fail(job, error, retry=retry)
        else:
            ok = await self.queue.finish(job.id, JobStatus.succeeded, result=result)
            status = JobStatus.succeeded if ok else None
        self._log_end(status, fields, started, error)
        return error

    async def _heartbeat(self, job: Job, fields: dict[str, Any]) -> None:
        """Extends the lease every visibility_timeout / 3 while this worker still owns the job."""
        while True:
            await asyncio.sleep(self.visibility_timeout / 3)
            try:
                owned = await self.queue.heartbeat(job.id)
            except Exception as exc:  # a database blip: keep trying until the handler ends
                log.warning("job_heartbeat_failed", error=type(exc).__name__, **fields)
                continue
            if not owned:
                log.warning("job_lease_lost", **fields)
                return

    def _log_end(
        self,
        status: JobStatus | None,
        fields: dict[str, Any],
        started: float,
        error: dict[str, Any] | None,
    ) -> None:
        if status is None:
            log.warning("job_lease_lost", **fields)
            return
        duration_ms = round((time.monotonic() - started) * 1000)
        error_code = error["code"] if error else None
        if status is JobStatus.queued:
            log.warning("job_retry_scheduled", **fields, error_code=error_code)
        elif status is JobStatus.dead:
            log.error("job_dead", **fields, duration_ms=duration_ms, error_code=error_code)
        elif status is JobStatus.cancelled:
            log.info("job_cancelled", **fields, duration_ms=duration_ms)
        else:
            log.info("job_succeeded", **fields, duration_ms=duration_ms)
