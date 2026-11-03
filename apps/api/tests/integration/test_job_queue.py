import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.testing import capture_logs

from tests.conftest import Committed
from tests.helpers import (
    accounts,
    add_job,
    app_error,
    job_row,
    make_worker,
    queue_cls,
    sql,
)


async def count(c: Committed, where: str = "true", **params: Any) -> int:
    async with c.engine.connect() as conn:
        query = text(f"SELECT count(*) FROM jobs WHERE {where}")  # noqa: S608
        result = await conn.execute(query, params)
        return int(result.scalar_one())


def past(seconds: int) -> datetime:
    return datetime.now(UTC) - timedelta(seconds=seconds)


async def boom(ctx: Any, payload: dict[str, Any]) -> None:
    raise RuntimeError("secret-xyz")


class TestFR_K1:
    async def test_fr_k1_2_rolled_back_enqueue_leaves_no_row(self, committed: Committed) -> None:
        async with AsyncSession(committed.engine) as session:
            await queue_cls().enqueue(session, workspace_id=committed.workspace_id, type="noop")
            await session.rollback()
        assert await count(committed) == 0

    async def test_fr_k1_2_committed_enqueue_leaves_one_queued_row(
        self, committed: Committed
    ) -> None:
        job_id = await add_job(committed.engine, committed.workspace_id, payload={"steps": 2})
        assert await count(committed) == 1
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "queued"
        assert row["attempts"] == 0
        assert row["max_attempts"] == 5
        assert row["progress"] == 0
        assert row["payload"] == {"steps": 2}
        assert row["cancel_requested"] is False
        assert row["locked_by"] is None

    async def test_fr_k1_4_claim_skips_a_locked_job_and_future_jobs(
        self, committed: Committed
    ) -> None:
        ran: list[uuid.UUID] = []

        async def rec(ctx: Any, payload: dict[str, Any]) -> None:
            ran.append(ctx.job_id)

        ws = committed.workspace_id
        oldest = await add_job(committed.engine, ws, "rec", run_after=past(60))
        next_up = await add_job(committed.engine, ws, "rec", run_after=past(30))
        later = await add_job(
            committed.engine, ws, "rec", run_after=datetime.now(UTC) + timedelta(hours=1)
        )
        worker = make_worker(committed.engine, handlers={"rec": rec})

        async with committed.engine.connect() as holder:
            await holder.execute(
                text("SELECT id FROM jobs WHERE id = :i FOR UPDATE"), {"i": oldest}
            )
            assert await asyncio.wait_for(worker.run_once(), timeout=2) is True
            assert ran == [next_up]
            await holder.rollback()

        assert (await job_row(committed.engine, oldest))["status"] == "queued"
        assert (await job_row(committed.engine, later))["status"] == "queued"
        assert await worker.run_once() is True
        assert ran == [next_up, oldest]
        assert await worker.run_once() is False
        assert (await job_row(committed.engine, later))["attempts"] == 0

    async def test_fr_k1_6_failing_handler_is_requeued_with_backoff(
        self, committed: Committed
    ) -> None:
        job_id = await add_job(committed.engine, committed.workspace_id, "boom")
        worker = make_worker(committed.engine, handlers={"boom": boom})
        with capture_logs() as logs:
            assert await worker.run_once() is True
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "queued"
        assert row["attempts"] == 1
        assert row["error"] == {"code": "job_failed", "message": "RuntimeError"}
        assert row["locked_by"] is None
        assert row["locked_until"] is None
        async with committed.engine.connect() as conn:
            delay = (
                await conn.execute(
                    text("SELECT extract(epoch FROM run_after - now()) FROM jobs WHERE id = :i"),
                    {"i": job_id},
                )
            ).scalar_one()
        assert 8 <= float(delay) <= 12
        assert "secret-xyz" not in str(row)
        assert "secret-xyz" not in str(logs)

    async def test_fr_k1_6_job_is_dead_when_attempts_run_out(self, committed: Committed) -> None:
        job_id = await add_job(committed.engine, committed.workspace_id, "boom", max_attempts=2)
        worker = make_worker(committed.engine, handlers={"boom": boom})
        assert await worker.run_once() is True
        await sql(
            committed.engine,
            "UPDATE jobs SET run_after = now() - interval '1 second' WHERE id = :i",
            i=job_id,
        )
        with capture_logs() as logs:
            assert await worker.run_once() is True
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "dead"
        assert row["attempts"] == 2
        assert row["error"] == {"code": "job_failed", "message": "RuntimeError"}
        assert row["locked_by"] is None
        assert "secret-xyz" not in str(logs)
        assert await worker.run_once() is False

    async def test_fr_k1_7_app_error_records_its_code_and_message(
        self, committed: Committed
    ) -> None:
        async def bad(ctx: Any, payload: dict[str, Any]) -> None:
            raise app_error("bad_input", 422, "Bad input")

        job_id = await add_job(committed.engine, committed.workspace_id, "bad")
        await make_worker(committed.engine, handlers={"bad": bad}).run_once()
        row = await job_row(committed.engine, job_id)
        assert row["error"] == {"code": "bad_input", "message": "Bad input"}
        assert row["status"] == "queued"

    async def test_fr_k1_7_unknown_job_type_is_dead_and_not_retried(
        self, committed: Committed
    ) -> None:
        job_id = await add_job(committed.engine, committed.workspace_id, "no_such_type")
        worker = make_worker(committed.engine, handlers={})
        await worker.run_once()
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "dead"
        assert row["error"]["code"] == "unknown_job_type"
        assert row["locked_by"] is None
        assert await worker.run_once() is False

    async def test_fr_k1_8_noop_job_succeeds(self, committed: Committed) -> None:
        job_id = await add_job(committed.engine, committed.workspace_id, payload={"steps": 3})
        assert await make_worker(committed.engine).run_once() is True
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "succeeded"
        assert row["progress"] == 100
        assert row["result"] == {"steps": 3}
        assert row["attempts"] == 1
        assert row["locked_by"] is None
        assert row["locked_until"] is None

    async def test_fr_k1_8_noop_rejects_a_payload_outside_its_range(
        self, committed: Committed
    ) -> None:
        job_id = await add_job(committed.engine, committed.workspace_id, payload={"steps": 0})
        await make_worker(committed.engine).run_once()
        row = await job_row(committed.engine, job_id)
        assert row["status"] != "succeeded"
        assert row["error"] is not None


class TestFR_K3:
    async def test_fr_k3_9_failure_of_a_cancel_requested_job_ends_cancelled(
        self, committed: Committed
    ) -> None:
        async def fail_after_cancel(ctx: Any, payload: dict[str, Any]) -> None:
            await sql(
                committed.engine,
                "UPDATE jobs SET cancel_requested = true WHERE id = :i",
                i=ctx.job_id,
            )
            raise RuntimeError("late failure")

        job_id = await add_job(committed.engine, committed.workspace_id, "fail")
        await make_worker(committed.engine, handlers={"fail": fail_after_cancel}).run_once()
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "cancelled"
        assert row["locked_by"] is None


class TestNFR_R1:
    async def test_nfr_r1_3_same_dedupe_key_returns_the_same_job(
        self, committed: Committed
    ) -> None:
        ws = committed.workspace_id
        async with AsyncSession(committed.engine, expire_on_commit=False) as session:
            first = await queue_cls().enqueue(
                session, workspace_id=ws, type="noop", dedupe_key="crawl:site-1"
            )
            again = await queue_cls().enqueue(
                session, workspace_id=ws, type="noop", dedupe_key="crawl:site-1"
            )
            assert again.id == first.id
            # The transaction is still usable: a later write in it commits.
            session.add(accounts().Workspace(name="Written after the duplicate"))
            await session.commit()
        third = await add_job(committed.engine, ws, dedupe_key="crawl:site-1")
        assert third == first.id
        assert await count(committed, "dedupe_key = 'crawl:site-1'") == 1
        async with committed.engine.connect() as conn:
            found = await conn.execute(
                text("SELECT count(*) FROM workspaces WHERE name = 'Written after the duplicate'")
            )
            assert found.scalar_one() == 1
        await sql(committed.engine, "DELETE FROM workspaces WHERE name LIKE 'Written after%'")

    async def test_nfr_r1_3_duplicate_is_returned_unchanged_in_any_status(
        self, committed: Committed
    ) -> None:
        ws = committed.workspace_id
        job_id = await add_job(
            committed.engine, ws, "noop", {"steps": 1}, dedupe_key="k", max_attempts=3
        )
        await sql(committed.engine, "UPDATE jobs SET status = 'succeeded' WHERE id = :i", i=job_id)
        again = await add_job(
            committed.engine, ws, "noop", {"steps": 9}, dedupe_key="k", max_attempts=7
        )
        assert again == job_id
        row = await job_row(committed.engine, job_id)
        assert (row["status"], row["payload"], row["max_attempts"]) == (
            "succeeded",
            {"steps": 1},
            3,
        )
        assert await count(committed) == 1

    async def test_nfr_r1_3_same_key_in_another_workspace_is_a_second_job(
        self, committed: Committed
    ) -> None:
        other = accounts().Workspace(name="Other Kitchen")
        async with AsyncSession(committed.engine, expire_on_commit=False) as session:
            session.add(other)
            await session.commit()
        try:
            a = await add_job(committed.engine, committed.workspace_id, dedupe_key="k")
            b = await add_job(committed.engine, other.id, dedupe_key="k")
            assert a != b
            assert await count(committed, "dedupe_key = 'k'") == 2
        finally:
            await sql(committed.engine, "DELETE FROM workspaces WHERE id = :i", i=other.id)

    async def test_nfr_r1_3_jobs_without_a_key_are_never_deduplicated(
        self, committed: Committed
    ) -> None:
        a = await add_job(committed.engine, committed.workspace_id)
        b = await add_job(committed.engine, committed.workspace_id)
        assert a != b
