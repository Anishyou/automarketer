from collections.abc import Iterator
from typing import Any

import pytest

from app.core.settings import Settings
from app.workers.queue import JobContext
from tests.conftest import Committed
from tests.helpers import (
    SENTRY_TEST_DSN,
    CapturingTransport,
    add_job,
    app_error,
    job_row,
    make_worker,
    reset_sentry,
    sentry_mod,
    sql,
)

SECRET = "secret" + "-payload"
PAYLOAD = {"token": SECRET, "nested": {"k": SECRET}}


@pytest.fixture(autouse=True)
def clean_sentry() -> Iterator[None]:
    reset_sentry()
    yield
    reset_sentry()


async def crash(ctx: JobContext, payload: dict[str, Any]) -> None:
    raise RuntimeError("handler crashed")


async def expected(ctx: JobContext, payload: dict[str, Any]) -> None:
    raise app_error("provider_error", 502, "Provider failed")


async def cancels(ctx: JobContext, payload: dict[str, Any]) -> None:
    update = "UPDATE jobs SET cancel_requested = true WHERE id = :i"
    await sql(ctx.queue.engine, update, i=ctx.job_id)
    await ctx.raise_if_cancelled()


HANDLERS: dict[str, Any] = {"crash": crash, "expected": expected, "cancels": cancels}


def start() -> CapturingTransport:
    transport = CapturingTransport()
    settings = Settings(_env_file=None, sentry_dsn=SENTRY_TEST_DSN)
    sentry_mod().init_sentry(settings, "worker", transport=transport)
    return transport


class TestNFR_O5:
    async def test_nfr_o5_7_a_crashing_handler_is_reported_once_per_attempt(
        self, committed: Committed
    ) -> None:
        transport = start()
        job_id = await add_job(committed.engine, committed.workspace_id, "crash", PAYLOAD)
        worker = make_worker(committed.engine, handlers=HANDLERS)
        assert await worker.run_once() is True
        row = await job_row(committed.engine, job_id)
        assert (row["status"], row["attempts"]) == ("queued", 1)
        assert len(transport.events) == 1
        event = transport.events[0]
        assert event["tags"]["job_type"] == "crash"
        assert event["tags"]["job_id"] == str(job_id)
        assert event["tags"]["workspace_id"] == str(committed.workspace_id)
        assert event["exception"]["values"][-1]["type"] == "RuntimeError"
        await sql(committed.engine, "UPDATE jobs SET run_after = now() WHERE id = :i", i=job_id)
        assert await worker.run_once() is True
        row = await job_row(committed.engine, job_id)
        assert (row["status"], row["attempts"]) == ("queued", 2)
        assert len(transport.events) == 2
        assert SECRET not in transport.raw.decode("utf-8", errors="replace")

    async def test_nfr_o5_7_a_job_that_runs_out_of_attempts_goes_dead_with_one_event(
        self, committed: Committed
    ) -> None:
        transport = start()
        job_id = await add_job(
            committed.engine, committed.workspace_id, "crash", PAYLOAD, max_attempts=1
        )
        await make_worker(committed.engine, handlers=HANDLERS).run_once()
        row = await job_row(committed.engine, job_id)
        assert (row["status"], row["attempts"]) == ("dead", 1)
        assert len(transport.events) == 1
        assert SECRET not in transport.raw.decode("utf-8", errors="replace")

    async def test_nfr_o5_7_app_errors_and_cancellations_are_not_reported(
        self, committed: Committed
    ) -> None:
        transport = start()
        failing = await add_job(committed.engine, committed.workspace_id, "expected", PAYLOAD)
        cancelled = await add_job(committed.engine, committed.workspace_id, "cancels", PAYLOAD)
        worker = make_worker(committed.engine, handlers=HANDLERS)
        assert await worker.run_once() is True
        assert await worker.run_once() is True
        assert (await job_row(committed.engine, failing))["status"] == "queued"
        assert (await job_row(committed.engine, cancelled))["status"] == "cancelled"
        assert transport.events == []
        # Control: the transport does receive a crash.
        await add_job(committed.engine, committed.workspace_id, "crash", PAYLOAD)
        assert await worker.run_once() is True
        assert len(transport.events) == 1
