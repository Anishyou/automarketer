"""The Postgres job queue (FR-K1, NFR-R1, NFR-R3): the only module that issues queue SQL, so a
Redis/arq swap stays behind JobQueue."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.tracing import traceparent
from app.domain.accounts import Workspace, not_deleting
from app.domain.jobs import Job, JobStatus

LEASE_EXPIRED = {
    "code": "lease_expired",
    "message": "The worker running this job stopped before it finished.",
}


def backoff_seconds(attempt: int) -> int:
    """Delay before retrying after failed attempt number `attempt` (1-based)."""
    delay: int = 10 * 2 ** (attempt - 1)  # annotated: mypy types int ** int as Any
    return min(delay, 3600)


class JobCancelled(Exception):
    """Raised by JobContext.raise_if_cancelled once a cancel was requested (FR-K3)."""


class JobQueue:
    """Worker-side queue operations for one worker id. Each runs in its own short transaction,
    and every write after the claim only applies while this worker still holds the lease."""

    def __init__(self, engine: AsyncEngine, worker_id: str, visibility_timeout: float) -> None:
        self.engine = engine
        self.worker_id = worker_id
        self.lease = timedelta(seconds=visibility_timeout)

    @staticmethod
    async def enqueue(
        db: AsyncSession,
        *,
        workspace_id: uuid.UUID,
        type: str,  # noqa: A002
        payload: Mapping[str, Any] | None = None,
        run_after: datetime | None = None,
        dedupe_key: str | None = None,
        max_attempts: int = 5,
    ) -> Job:
        """Adds a job in the caller's transaction (no commit). An existing job with the same
        (workspace_id, dedupe_key), in any status, is returned unchanged instead."""
        values: dict[str, Any] = {
            "workspace_id": workspace_id,
            "type": type,
            "payload": dict(payload or {}),
            "dedupe_key": dedupe_key,
            "max_attempts": max_attempts,
            "trace_parent": traceparent(),
        }
        if run_after is not None:
            values["run_after"] = run_after
        # ON CONFLICT, not a caught IntegrityError: an error would abort the caller's transaction.
        stmt = (
            insert(Job)
            .values(**values)
            .on_conflict_do_nothing(
                index_elements=["workspace_id", "dedupe_key"],
                index_where=Job.dedupe_key.is_not(None),
            )
            .returning(Job)
        )
        job = await db.scalar(stmt)
        if job is None:
            job = await db.scalar(
                select(Job).where(Job.workspace_id == workspace_id, Job.dedupe_key == dedupe_key)
            )
            assert job is not None  # the conflicting row exists: ON CONFLICT saw it
        return job

    async def claim(self) -> Job | None:
        """Takes the next runnable job: queued and due, or running with an expired lease (its
        worker crashed). An expired job that may not run again is finished here instead and
        comes back with that final status. The jobs of a workspace being deleted wait, so they run
        if the deletion is cancelled; only its export still runs, until then (FR-L5)."""
        runnable = or_(
            and_(
                Job.status == JobStatus.queued,
                Job.run_after <= func.now(),
                Job.cancel_requested.is_(False),
            ),
            and_(Job.status == JobStatus.running, Job.locked_until < func.now()),
        )
        async with AsyncSession(self.engine, expire_on_commit=False) as s, s.begin():
            job = await s.scalar(
                select(Job)
                .where(
                    runnable,
                    or_(
                        not_deleting(Job.workspace_id),
                        and_(
                            Job.type == "workspace_export",
                            exists().where(
                                Workspace.id == Job.workspace_id,
                                Workspace.delete_after > func.now(),
                            ),
                        ),
                    ),
                )
                # A webhook waits on someone else's server and nobody waits for an alt text, so they
                # never go ahead of other work.
                .order_by(
                    Job.type.in_(["webhook_delivery", "asset_alt_text"]), Job.run_after, Job.id
                )
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if job is None:
                return None
            if job.status is JobStatus.running and job.cancel_requested:
                job.status = JobStatus.cancelled
            elif job.status is JobStatus.running and job.attempts >= job.max_attempts:
                job.status, job.error = JobStatus.dead, LEASE_EXPIRED
            else:
                job.status, job.attempts = JobStatus.running, job.attempts + 1
                job.locked_by = self.worker_id
                # The database clock (the transaction's now()), never the worker's.
                now = (await s.execute(select(func.now()))).scalar_one()
                job.locked_until = now + self.lease
                return job
            job.locked_by = job.locked_until = None
            return job

    async def _update(self, job_id: uuid.UUID, **values: Any) -> bool:
        """Writes `values` only while this worker holds the job; False if the lease was lost."""
        async with self.engine.begin() as conn:
            result = await conn.execute(
                update(Job)
                .where(
                    Job.id == job_id,
                    Job.locked_by == self.worker_id,
                    Job.status == JobStatus.running,
                )
                .values(**values)
            )
        return result.rowcount == 1

    async def heartbeat(self, job_id: uuid.UUID) -> bool:
        return await self._update(job_id, locked_until=func.now() + self.lease)

    async def set_progress(self, job_id: uuid.UUID, pct: int) -> bool:
        return await self._update(job_id, progress=pct)

    async def cancel_requested(self, job_id: uuid.UUID) -> bool:
        async with self.engine.connect() as conn:
            return bool(await conn.scalar(select(Job.cancel_requested).where(Job.id == job_id)))

    async def finish(
        self,
        job_id: uuid.UUID,
        status: JobStatus,
        *,
        result: dict[str, Any] | None = None,
        error: dict[str, str] | None = None,
    ) -> bool:
        values: dict[str, Any] = {"status": status, "locked_by": None, "locked_until": None}
        if status is JobStatus.succeeded:
            values |= {"result": result, "progress": 100}
        if error is not None:
            values["error"] = error
        return await self._update(job_id, **values)

    async def fail(
        self, job: Job, error: dict[str, str], *, retry: bool = True
    ) -> JobStatus | None:
        """Records a failed attempt: cancelled if a cancel was requested, queued again after the
        backoff while attempts remain and `retry` is set, else dead. None if the lease was lost."""
        async with self.engine.begin() as conn:
            cancel = await conn.scalar(
                select(Job.cancel_requested)
                .where(
                    Job.id == job.id,
                    Job.locked_by == self.worker_id,
                    Job.status == JobStatus.running,
                )
                .with_for_update()
            )
            if cancel is None:
                return None
            values: dict[str, Any] = {"error": error, "locked_by": None, "locked_until": None}
            if cancel:
                values["status"] = JobStatus.cancelled
            elif retry and job.attempts < job.max_attempts:
                delay = timedelta(seconds=backoff_seconds(job.attempts))
                values |= {"status": JobStatus.queued, "run_after": func.now() + delay}
            else:
                values["status"] = JobStatus.dead
            await conn.execute(update(Job).where(Job.id == job.id).values(**values))
        status: JobStatus = values["status"]
        return status


@dataclass(frozen=True)
class JobContext:
    """What a handler gets besides its payload."""

    job_id: uuid.UUID
    workspace_id: uuid.UUID
    attempt: int
    queue: JobQueue

    async def set_progress(self, pct: int) -> None:
        await self.queue.set_progress(self.job_id, pct)

    async def raise_if_cancelled(self) -> None:
        if await self.queue.cancel_requested(self.job_id):
            raise JobCancelled
