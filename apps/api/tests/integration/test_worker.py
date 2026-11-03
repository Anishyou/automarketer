import asyncio
import os
import signal
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from structlog.testing import capture_logs

from tests.conftest import Committed
from tests.helpers import (
    API_ROOT,
    add_job,
    default_handlers,
    job_row,
    make_worker,
    sql,
    wait_for_status,
    wait_until,
)


class TestFR_K1:
    async def test_fr_k1_9_heartbeat_keeps_a_long_job_from_a_second_worker(
        self, committed: Committed
    ) -> None:
        job_id = await add_job(
            committed.engine, committed.workspace_id, payload={"steps": 6, "step_seconds": 0.5}
        )
        first = make_worker(committed.engine, worker_id="worker-a", visibility_timeout=1)
        second = make_worker(committed.engine, worker_id="worker-b", visibility_timeout=1)
        task = asyncio.create_task(first.run_once())
        await wait_for_status(committed.engine, job_id, "running")
        polls = []
        while not task.done():
            polls.append(await second.run_once())
            await asyncio.sleep(0.1)
        assert await task is True
        assert len(polls) >= 5
        assert not any(polls)
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "succeeded"
        assert row["attempts"] == 1

    async def test_fr_k1_10_two_workers_share_ten_jobs_without_overlap(
        self, committed: Committed, migrated_database_url: str
    ) -> None:
        ids = [
            await add_job(
                committed.engine,
                committed.workspace_id,
                payload={"steps": 2, "step_seconds": 0.05},
            )
            for _ in range(10)
        ]
        engines = [create_async_engine(migrated_database_url) for _ in range(2)]
        seen: list[list[uuid.UUID]] = [[], []]
        noop = default_handlers()["noop"]

        def recorder(index: int) -> Any:
            async def handler(ctx: Any, payload: dict[str, Any]) -> Any:
                seen[index].append(ctx.job_id)
                return await noop(ctx, payload)

            return handler

        workers = [
            make_worker(engines[i], worker_id=f"worker-{i}", handlers={"noop": recorder(i)})
            for i in range(2)
        ]
        tasks = [asyncio.create_task(w.run()) for w in workers]
        try:

            async def all_done() -> bool:
                rows = [await job_row(committed.engine, i) for i in ids]
                return all(r["status"] in {"succeeded", "dead", "cancelled"} for r in rows)

            await wait_until(all_done, timeout=20)
        finally:
            for w in workers:
                w.stop()
            await asyncio.wait_for(asyncio.gather(*tasks), timeout=10)
            for e in engines:
                await e.dispose()
        for i in ids:
            row = await job_row(committed.engine, i)
            assert row["status"] == "succeeded"
            assert row["attempts"] == 1
        everything = seen[0] + seen[1]
        assert sorted(everything) == sorted(ids)
        assert seen[0]
        assert seen[1]


class TestNFR_R3:
    async def test_nfr_r3_11_expired_lease_is_taken_over_by_another_worker(
        self, committed: Committed
    ) -> None:
        job_id = await add_job(committed.engine, committed.workspace_id, payload={"steps": 1})
        # Worker A claimed the job and then died: running, leased to A for two more seconds.
        await sql(
            committed.engine,
            "UPDATE jobs SET status = 'running', attempts = 1, locked_by = 'worker-a', "
            "locked_until = now() + interval '2 seconds' WHERE id = :i",
            i=job_id,
        )
        b = make_worker(committed.engine, worker_id="worker-b", visibility_timeout=1)
        assert await b.run_once() is False
        row = await job_row(committed.engine, job_id)
        assert (row["status"], row["locked_by"], row["attempts"]) == ("running", "worker-a", 1)

        async def ran() -> bool:
            return bool(await b.run_once())

        await wait_until(ran, timeout=8)
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "succeeded"
        assert row["attempts"] == 2
        assert row["locked_by"] is None

    async def test_nfr_r3_11_late_write_from_the_old_owner_changes_nothing(
        self, committed: Committed
    ) -> None:
        started, release = asyncio.Event(), asyncio.Event()

        async def slow(ctx: Any, payload: dict[str, Any]) -> dict[str, Any]:
            started.set()
            await release.wait()
            return {"late": True}

        job_id = await add_job(committed.engine, committed.workspace_id, "slow")
        a = make_worker(
            committed.engine, handlers={"slow": slow}, worker_id="worker-a", visibility_timeout=1
        )
        with capture_logs() as logs:
            task = asyncio.create_task(a.run_once())
            await asyncio.wait_for(started.wait(), timeout=5)
            # Another worker has taken the job over.
            await sql(
                committed.engine,
                "UPDATE jobs SET locked_by = 'worker-b', attempts = 2, "
                "locked_until = now() + interval '1 hour' WHERE id = :i",
                i=job_id,
            )
            await asyncio.sleep(0.8)  # at least one heartbeat of A finds the lease gone
            release.set()
            await asyncio.wait_for(task, timeout=5)
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "running"
        assert row["locked_by"] == "worker-b"
        assert row["attempts"] == 2
        assert row["result"] is None
        assert row["progress"] == 0
        assert "job_lease_lost" in [entry["event"] for entry in logs]

    async def test_nfr_r3_11_expired_job_without_attempts_left_is_dead(
        self, committed: Committed
    ) -> None:
        ran: list[uuid.UUID] = []

        async def rec(ctx: Any, payload: dict[str, Any]) -> None:
            ran.append(ctx.job_id)

        job_id = await add_job(committed.engine, committed.workspace_id, "rec", max_attempts=1)
        await sql(
            committed.engine,
            "UPDATE jobs SET status = 'running', attempts = 1, locked_by = 'worker-a', "
            "locked_until = now() + interval '1 second' WHERE id = :i",
            i=job_id,
        )
        b = make_worker(committed.engine, handlers={"rec": rec}, worker_id="worker-b")

        async def finished() -> bool:
            await b.run_once()
            return bool((await job_row(committed.engine, job_id))["status"] != "running")

        await wait_until(finished, timeout=8)
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "dead"
        assert row["error"]["code"] == "lease_expired"
        assert ran == []

    async def test_nfr_r3_12_stop_lets_the_running_job_finish_and_claims_nothing_new(
        self, committed: Committed
    ) -> None:
        ws = committed.workspace_id
        first = await add_job(
            committed.engine,
            ws,
            payload={"steps": 4, "step_seconds": 0.25},
            run_after=datetime.now(UTC) - timedelta(seconds=60),
        )
        second = await add_job(
            committed.engine,
            ws,
            payload={"steps": 1},
            run_after=datetime.now(UTC) - timedelta(seconds=30),
        )
        worker = make_worker(committed.engine)
        task = asyncio.create_task(worker.run())
        await wait_for_status(committed.engine, first, "running")
        worker.stop()
        await asyncio.wait_for(task, timeout=5)
        assert (await job_row(committed.engine, first))["status"] == "succeeded"
        assert (await job_row(committed.engine, second))["status"] == "queued"

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals; runs in CI")
    async def test_nfr_r3_13_sigterm_finishes_the_job_and_exits_zero(
        self, committed: Committed, migrated_database_url: str
    ) -> None:
        job_id = await add_job(
            committed.engine, committed.workspace_id, payload={"steps": 10, "step_seconds": 0.2}
        )
        env = {**os.environ, "DATABASE_URL": migrated_database_url}
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "app.worker",
            cwd=API_ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            await wait_for_status(committed.engine, job_id, "running", timeout=20)
            proc.send_signal(signal.SIGTERM)
            started = time.monotonic()
            code = await asyncio.wait_for(proc.wait(), timeout=10)
            assert code == 0
            assert time.monotonic() - started < 10
        finally:
            if proc.returncode is None:
                proc.kill()
        assert (await job_row(committed.engine, job_id))["status"] == "succeeded"
