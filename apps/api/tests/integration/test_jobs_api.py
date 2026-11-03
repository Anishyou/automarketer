import asyncio
import importlib
import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from httpx import AsyncClient, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.api.test_route_protection import operations
from tests.conftest import Committed
from tests.helpers import (
    SignIn,
    accounts,
    add_job,
    as_,
    client_for,
    job_row,
    make_app,
    make_worker,
    queue_cls,
    wait_for_status,
)

JOB_KEYS = {
    "id",
    "type",
    "status",
    "progress",
    "attempts",
    "max_attempts",
    "cancel_requested",
    "result",
    "error",
    "run_after",
    "created_at",
    "updated_at",
}
NOT_FOUND = {"code": "job_not_found", "message": "Job not found"}


def err(response: Response) -> dict[str, Any]:
    error: dict[str, Any] = response.json()["error"]
    return error


async def make_job(db: AsyncSession, workspace: Any, **set_columns: Any) -> Any:
    """A job in `workspace` (inside the rolled-back session), with extra columns set by SQL."""
    job = await queue_cls().enqueue(
        db, workspace_id=workspace.id, type="noop", payload={"secret": "payload-xyz"}
    )
    if set_columns:
        assignments = ", ".join(f"{k} = CAST(:{k} AS {t})" for k, (_, t) in set_columns.items())
        params = {k: v for k, (v, _) in set_columns.items()}
        query = text(f"UPDATE jobs SET {assignments} WHERE id = :i")  # noqa: S608
        await db.execute(query, {**params, "i": job.id})
    return job


async def row(db: AsyncSession, job_id: Any) -> Any:
    return (await db.execute(text("SELECT * FROM jobs WHERE id = :i"), {"i": job_id})).one()


class TestFR_K2:
    @pytest.mark.parametrize("role", ["owner", "viewer"])
    async def test_fr_k2_14_member_reads_job_status_without_payload_or_locks(
        self,
        role: str,
        auth_client: AsyncClient,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
    ) -> None:
        job = await make_job(
            db_session,
            workspace,
            status=("succeeded", "varchar"),
            progress=(100, "int"),
            attempts=(1, "int"),
            result=(json.dumps({"steps": 3}), "jsonb"),
        )
        response = await auth_client.get(f"/v1/jobs/{job.id}", headers=as_(await sign_in(role)))
        assert response.status_code == 200
        body = response.json()
        assert set(body) == JOB_KEYS
        assert body["id"] == str(job.id)
        assert body["type"] == "noop"
        assert body["status"] == "succeeded"
        assert body["progress"] == 100
        assert body["attempts"] == 1
        assert body["max_attempts"] == 5
        assert body["cancel_requested"] is False
        assert body["result"] == {"steps": 3}
        assert body["error"] is None
        assert "payload-xyz" not in response.text

    async def test_fr_k2_14_failed_job_shows_its_error(
        self, auth_client: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        failure = {"code": "job_failed", "message": "RuntimeError"}
        job = await make_job(
            db_session,
            workspace,
            status=("dead", "varchar"),
            error=(json.dumps(failure), "jsonb"),
        )
        response = await auth_client.get(f"/v1/jobs/{job.id}", headers=as_(await sign_in("viewer")))
        assert response.status_code == 200
        assert response.json()["status"] == "dead"
        assert response.json()["error"] == failure
        assert response.json()["result"] is None

    async def test_fr_k2_15_unknown_foreign_and_malformed_ids_look_identical(
        self, auth_client: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        elsewhere = accounts().Workspace(name="Elsewhere")
        db_session.add(elsewhere)
        await db_session.flush()
        foreign = await make_job(db_session, elsewhere)
        mine = await make_job(db_session, workspace)
        owner = as_(await sign_in("owner"))
        stranger = as_(await sign_in(None))
        attempts = [
            (owner, foreign.id),
            (owner, uuid.uuid4()),
            (owner, "not-a-uuid"),
            (stranger, mine.id),
        ]
        for headers, job_id in attempts:
            for method, suffix in (("GET", ""), ("POST", "/cancel")):
                response = await auth_client.request(
                    method, f"/v1/jobs/{job_id}{suffix}", headers=headers
                )
                assert response.status_code == 404, (method, job_id)
                assert err(response)["code"] == NOT_FOUND["code"]
                assert err(response)["message"] == NOT_FOUND["message"]
        assert (await row(db_session, foreign.id)).cancel_requested is False
        assert (await row(db_session, mine.id)).cancel_requested is False

    async def test_fr_k2_15_no_cookie_is_401_and_both_routes_declare_security(
        self, auth_client: AsyncClient, db_session: AsyncSession, workspace: Any
    ) -> None:
        job = await make_job(db_session, workspace)
        for method, suffix in (("GET", ""), ("POST", "/cancel")):
            response = await auth_client.request(method, f"/v1/jobs/{job.id}{suffix}")
            assert response.status_code == 401
            assert err(response)["code"] == "unauthenticated"
        ops = operations(make_app())
        assert ops[("GET", "/v1/jobs/{job_id}")].get("security")
        assert ops[("POST", "/v1/jobs/{job_id}/cancel")].get("security")


@pytest.fixture
async def live(committed: Committed) -> AsyncIterator[AsyncClient]:
    """API client whose requests read and write the committed data a worker also sees."""
    app = make_app()
    sessions = async_sessionmaker(committed.engine, expire_on_commit=False)

    async def override() -> AsyncIterator[AsyncSession]:
        async with sessions() as session:
            yield session

    get_db = importlib.import_module("app.db.session").get_db
    app.dependency_overrides[get_db] = override
    async with client_for(app) as c:
        c.base_url = httpx.URL("https://test")
        yield c


class TestFR_K3:
    @pytest.mark.parametrize("final", ["succeeded", "dead", "cancelled"])
    async def test_fr_k3_17_finished_job_cannot_be_cancelled(
        self,
        final: str,
        auth_client: AsyncClient,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
    ) -> None:
        job = await make_job(db_session, workspace, status=(final, "varchar"))
        before = await row(db_session, job.id)
        response = await auth_client.post(
            f"/v1/jobs/{job.id}/cancel", headers=as_(await sign_in("editor"))
        )
        assert response.status_code == 409
        assert err(response)["code"] == "job_not_cancellable"
        assert err(response)["message"] == "This job has already finished."
        assert await row(db_session, job.id) == before

    async def test_fr_k3_17_viewer_cannot_cancel(
        self, auth_client: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        job = await make_job(db_session, workspace)
        before = await row(db_session, job.id)
        response = await auth_client.post(
            f"/v1/jobs/{job.id}/cancel", headers=as_(await sign_in("viewer"))
        )
        assert response.status_code == 403
        assert err(response)["code"] == "forbidden"
        after = await row(db_session, job.id)
        assert after.cancel_requested is False
        assert after == before

    async def test_fr_k3_16_cancelling_a_queued_job_cancels_it_at_once(
        self, live: AsyncClient, committed: Committed
    ) -> None:
        job_id = await add_job(committed.engine, committed.workspace_id)
        token = await committed.sign_in("editor")
        response = await live.post(f"/v1/jobs/{job_id}/cancel", headers=as_(token))
        assert response.status_code == 200
        assert set(response.json()) == JOB_KEYS
        assert response.json()["status"] == "cancelled"
        assert response.json()["cancel_requested"] is True
        worker = make_worker(committed.engine)
        assert await worker.run_once() is False
        row_ = await job_row(committed.engine, job_id)
        assert (row_["status"], row_["attempts"]) == ("cancelled", 0)

    async def test_fr_k3_16_cancelling_a_running_job_stops_it_between_steps(
        self, live: AsyncClient, committed: Committed
    ) -> None:
        job_id = await add_job(
            committed.engine,
            committed.workspace_id,
            payload={"steps": 20, "step_seconds": 0.1},
        )
        token = await committed.sign_in("editor")
        worker = make_worker(committed.engine)
        task = asyncio.create_task(worker.run_once())
        await wait_for_status(committed.engine, job_id, "running")
        response = await live.post(f"/v1/jobs/{job_id}/cancel", headers=as_(token))
        assert response.status_code == 200
        assert response.json()["status"] == "running"
        assert response.json()["cancel_requested"] is True
        assert await asyncio.wait_for(task, timeout=10) is True
        row_ = await job_row(committed.engine, job_id)
        assert row_["status"] == "cancelled"
        assert row_["progress"] < 100
        assert row_["attempts"] == 1
        assert row_["locked_by"] is None
        assert await worker.run_once() is False
        got = await live.get(f"/v1/jobs/{job_id}", headers=as_(token))
        assert got.json()["status"] == "cancelled"
