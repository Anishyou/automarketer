import uuid
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.api.test_route_protection import MUTATING, PUBLIC, SESSION_ONLY, operations
from tests.helpers import SignIn, make_app, queue_cls

WS = "/v1/workspaces/{}"
FORBIDDEN = "You don't have permission to do that."

# Every operation outside PUBLIC and SESSION_ONLY, read from the schema at collection time.
SCOPED = sorted(set(operations(make_app())) - PUBLIC - SESSION_ONLY)
WRITES = [op for op in SCOPED if op[0] in MUTATING]
# An empty list would make parametrize skip silently; a sentinel makes the test fail instead.
SCOPED_P = SCOPED or [("NONE", "NONE")]
WRITES_P = WRITES or [("NONE", "NONE")]


def as_(token: str) -> dict[str, str]:
    return {"Cookie": f"am_session={token}"}


def fill(path: str, workspace_id: Any, job_id: Any = None) -> str:
    """Real workspace and job ids where the path asks for them, random UUIDs elsewhere."""
    out = path.replace("{workspace_id}", str(workspace_id))
    if job_id is not None:
        out = out.replace("{job_id}", str(job_id))
    while "{" in out:
        out = out[: out.index("{")] + str(uuid.uuid4()) + out[out.index("}") + 1 :]
    return out


def err(response: Response) -> dict[str, str]:
    error: dict[str, str] = response.json()["error"]
    return error


async def name_of(db: AsyncSession, ws_id: Any) -> str:
    row = await db.execute(text("select name from workspaces where id = :i"), {"i": ws_id})
    return str(row.scalar_one())


async def row_of(db: AsyncSession, ws_id: Any) -> Any:
    return (await db.execute(text("select * from workspaces where id = :i"), {"i": ws_id})).one()


async def job_row(db: AsyncSession, job_id: Any) -> Any:
    return (await db.execute(text("select * from jobs where id = :i"), {"i": job_id})).one()


async def target_of(db: AsyncSession, workspace: Any, path: str) -> tuple[Any, Any]:
    """(job id or None, the row the operation must leave unchanged). A path with {job_id} is
    aimed at a real job in `workspace`; every other path at the workspace row itself."""
    if "{job_id}" not in path:
        return None, await row_of(db, workspace.id)
    job = await queue_cls().enqueue(db, workspace_id=workspace.id, type="noop")
    return job.id, await job_row(db, job.id)


class TestFR_A3:
    @pytest.mark.parametrize("role", ["owner", "admin"])
    async def test_fr_a3_3_owner_and_admin_can_read_and_rename(
        self,
        role: str,
        auth_client: AsyncClient,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
    ) -> None:
        headers = as_(await sign_in(role))
        url = WS.format(workspace.id)
        got = await auth_client.get(url, headers=headers)
        assert got.status_code == 200
        assert got.json() == {"id": str(workspace.id), "name": "Nori Kitchen"}
        renamed = await auth_client.patch(
            url, json={"name": "  Night Owl Group  "}, headers=headers
        )
        assert renamed.status_code == 200
        assert renamed.json() == {"id": str(workspace.id), "name": "Night Owl Group"}
        assert await name_of(db_session, workspace.id) == "Night Owl Group"

    @pytest.mark.parametrize("role", ["editor", "viewer"])
    async def test_fr_a3_4_editor_and_viewer_cannot_rename(
        self,
        role: str,
        auth_client: AsyncClient,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
    ) -> None:
        headers = as_(await sign_in(role))
        url = WS.format(workspace.id)
        got = await auth_client.get(url, headers=headers)
        assert got.status_code == 200
        assert set(got.json()) == {"id", "name"}
        denied = await auth_client.patch(url, json={"name": "Hijacked"}, headers=headers)
        assert denied.status_code == 403
        assert err(denied)["code"] == "forbidden"
        assert err(denied)["message"] == FORBIDDEN
        assert await name_of(db_session, workspace.id) == "Nori Kitchen"

    @pytest.mark.parametrize("name", ["   ", "x" * 101])
    async def test_fr_a3_5_invalid_name_is_422(
        self,
        name: str,
        auth_client: AsyncClient,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
    ) -> None:
        headers = as_(await sign_in("owner"))
        response = await auth_client.patch(
            WS.format(workspace.id), json={"name": name}, headers=headers
        )
        assert response.status_code == 422
        assert err(response)["code"] == "validation_error"
        assert await name_of(db_session, workspace.id) == "Nori Kitchen"

    async def test_fr_a3_5_hundred_character_name_is_accepted(
        self, auth_client: AsyncClient, workspace: Any, sign_in: SignIn
    ) -> None:
        headers = as_(await sign_in("owner"))
        response = await auth_client.patch(
            WS.format(workspace.id), json={"name": "x" * 100}, headers=headers
        )
        assert response.status_code == 200
        assert response.json()["name"] == "x" * 100

    async def test_fr_a3_6_unknown_foreign_and_malformed_ids_look_identical(
        self, auth_client: AsyncClient, workspace: Any, sign_in: SignIn
    ) -> None:
        headers = as_(await sign_in(None))
        responses = [
            await auth_client.get(WS.format(ident), headers=headers)
            for ident in (workspace.id, uuid.uuid4(), "not-a-uuid")
        ]
        assert [r.status_code for r in responses] == [404, 404, 404]
        assert {(err(r)["code"], err(r)["message"]) for r in responses} == {
            ("workspace_not_found", "Workspace not found")
        }

    def test_fr_a3_7_parameter_list_includes_patch_workspace(self) -> None:
        assert ("PATCH", "/v1/workspaces/{workspace_id}") in WRITES

    def test_fr_b1_3_parameter_list_includes_create_brand(self) -> None:
        assert ("POST", "/v1/workspaces/{workspace_id}/brands") in WRITES

    def test_fr_a3_7_parameter_list_includes_job_cancel(self) -> None:
        assert ("POST", "/v1/jobs/{job_id}/cancel") in WRITES

    @pytest.mark.parametrize(("method", "path"), WRITES_P)
    async def test_fr_a3_7_viewer_gets_403_on_every_mutating_route(
        self,
        method: str,
        path: str,
        auth_client: AsyncClient,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
    ) -> None:
        assert method != "NONE", "no mutating workspace-scoped operation in the OpenAPI schema"
        job_id, before = await target_of(db_session, workspace, path)
        response = await auth_client.request(
            method, fill(path, workspace.id, job_id), json={}, headers=as_(await sign_in("viewer"))
        )
        assert response.status_code == 403
        assert err(response)["code"] == "forbidden"
        after = await (job_row(db_session, job_id) if job_id else row_of(db_session, workspace.id))
        assert after == before


class TestNFR_S1:
    def test_nfr_s1_8_operation_lists_are_not_empty(self) -> None:
        assert SCOPED
        assert WRITES

    def test_nfr_s1_8_job_routes_take_part_in_the_checks(self) -> None:
        assert ("GET", "/v1/jobs/{job_id}") in SCOPED
        assert ("POST", "/v1/jobs/{job_id}/cancel") in SCOPED

    @pytest.mark.parametrize(("method", "path"), SCOPED_P)
    async def test_nfr_s1_8_non_member_gets_404_on_every_scoped_operation(
        self,
        method: str,
        path: str,
        auth_client: AsyncClient,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
    ) -> None:
        assert method != "NONE", "no workspace-scoped operation in the OpenAPI schema"
        body: dict[str, Any] | None = {} if method in MUTATING else None
        job_id, _ = await target_of(db_session, workspace, path)
        response = await auth_client.request(
            method, fill(path, workspace.id, job_id), headers=as_(await sign_in(None)), json=body
        )
        assert response.status_code == 404
        assert err(response)["code"] == ("job_not_found" if job_id else "workspace_not_found")
