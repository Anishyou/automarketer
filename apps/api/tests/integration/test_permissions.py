import importlib
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import Base
from tests.api.test_route_protection import MUTATING, PUBLIC, SESSION_ONLY, operations
from tests.helpers import SignIn, accounts, make_app, queue_cls

WS = "/v1/workspaces/{}"
FORBIDDEN = "You don't have permission to do that."

# Every operation outside PUBLIC and SESSION_ONLY, read from the schema at collection time.
SCOPED = sorted(set(operations(make_app())) - PUBLIC - SESSION_ONLY)
# Drawing a frame is a POST only for its body; a viewer may (test_video_script).
READING = {("POST", "/v1/posts/{post_id}/video/preview")}
WRITES = [op for op in SCOPED if op[0] in MUTATING and op not in READING]
# An empty list would make parametrize skip silently; a sentinel makes the test fail instead.
SCOPED_P = SCOPED or [("NONE", "NONE")]
WRITES_P = WRITES or [("NONE", "NONE")]


def as_(token: str) -> dict[str, str]:
    return {"Cookie": f"am_session={token}"}


def fill(path: str, ids: dict[str, Any]) -> str:
    """Real ids where the path names them (`ids`), random UUIDs elsewhere."""
    out = path
    for name, value in ids.items():
        out = out.replace("{" + name + "}", str(value))
    while "{" in out:
        out = out[: out.index("{")] + str(uuid.uuid4()) + out[out.index("}") + 1 :]
    return out


def err(response: Response) -> dict[str, str]:
    error: dict[str, str] = response.json()["error"]
    return error


async def name_of(db: AsyncSession, ws_id: Any) -> str:
    row = await db.execute(text("select name from workspaces where id = :i"), {"i": ws_id})
    return str(row.scalar_one())


async def row_of(db: AsyncSession, table: str, row_id: Any) -> Any:
    t = Base.metadata.tables[table]
    return (await db.execute(select(t).where(t.c.id == row_id))).one()


async def target_of(db: AsyncSession, workspace: Any, path: str) -> tuple[dict[str, Any], str]:
    """(the path's real ids, the table of the row the operation targets and must leave unchanged,
    whose id is ids[<singular>_id]). A path with {job_id}, {api_key_id}, {webhook_id},
    {membership_id}, {invite_id}, {asset_id} or {brand_id} is aimed at a real row of that kind in
    `workspace`; every other path at the workspace row itself."""
    ids: dict[str, Any] = {"workspace_id": workspace.id}
    if "{job_id}" in path:
        ids["job_id"] = (await queue_cls().enqueue(db, workspace_id=workspace.id, type="noop")).id
        return ids, "jobs"
    if "{api_key_id}" in path:
        mod = accounts()
        creator = mod.User(email=f"{uuid.uuid4().hex}@example.com")
        db.add(creator)
        await db.flush()
        key = mod.ApiKey(
            workspace_id=workspace.id,
            name="Zapier",
            prefix="am_live_0000",
            key_hash=uuid.uuid4().hex,
            role=mod.Role.viewer,
            created_by=creator.id,
        )
        db.add(key)
        await db.flush()
        ids["api_key_id"] = key.id
        return ids, "api_keys"
    if "{webhook_id}" in path:
        hook = importlib.import_module("app.domain.webhooks").Webhook(
            workspace_id=workspace.id,
            url="https://hooks.example",
            events=["post.failed"],
            secret=b"x",
        )
        db.add(hook)
        await db.flush()
        ids["webhook_id"] = hook.id
        return ids, "webhooks"
    if "{learning_id}" in path:
        brand = importlib.import_module("app.domain.brands").Brand(workspace_id=workspace.id)
        db.add(brand)
        await db.flush()
        learning = importlib.import_module("app.domain.learnings").Learning(
            workspace_id=workspace.id, brand_id=brand.id, text="t", evidence="e", posts=[]
        )
        db.add(learning)
        await db.flush()
        ids["learning_id"] = learning.id
        return ids, "learnings"
    if "{client_link_id}" in path:
        ids["brand_id"] = uuid.uuid4()
        await db.execute(
            insert(Base.metadata.tables["brands"]).values(
                id=ids["brand_id"], workspace_id=workspace.id
            )
        )
        maker = accounts().User(email=f"{uuid.uuid4().hex}@example.com")
        db.add(maker)
        await db.flush()
        ids["client_link_id"] = uuid.uuid4()
        await db.execute(
            insert(Base.metadata.tables["client_links"]).values(
                id=ids["client_link_id"],
                workspace_id=workspace.id,
                brand_id=ids["brand_id"],
                created_by=maker.id,
                name="n",
                expires_at=datetime.now(UTC),
            )
        )
        return ids, "client_links"
    if "{membership_id}" in path or "{invite_id}" in path:
        mod = accounts()
        row: Any
        if "{invite_id}" in path:
            row = mod.Invite(
                workspace_id=workspace.id,
                email=f"{uuid.uuid4().hex}@example.com",
                role=mod.Role.viewer,
                token_hash=uuid.uuid4().hex,
                expires_at=datetime.now(UTC),
            )
        else:
            person = mod.User(email=f"{uuid.uuid4().hex}@example.com")
            db.add(person)
            await db.flush()
            row = mod.Membership(workspace_id=workspace.id, user_id=person.id, role=mod.Role.editor)
        db.add(row)
        await db.flush()
        table = row.__tablename__
        ids[table.removesuffix("s") + "_id"] = row.id
        return ids, table
    if not any(
        p in path
        for p in ("{brand_id}", "{asset_id}", "{calendar_slot_id}", "{post_id}", "{voice_post_id}")
    ):
        return ids, "workspaces"
    ids["brand_id"] = uuid.uuid4()
    await db.execute(
        insert(Base.metadata.tables["brands"]).values(id=ids["brand_id"], workspace_id=workspace.id)
    )
    if "{voice_post_id}" in path:
        ids["voice_post_id"] = uuid.uuid4()
        await db.execute(
            insert(Base.metadata.tables["voice_posts"]).values(
                id=ids["voice_post_id"],
                workspace_id=workspace.id,
                brand_id=ids["brand_id"],
                remote_id="1",
                caption="c",
            )
        )
        return ids, "voice_posts"
    if "{calendar_slot_id}" in path or "{post_id}" in path:
        ids["calendar_slot_id"] = uuid.uuid4()
        await db.execute(
            insert(Base.metadata.tables["calendar_slots"]).values(
                id=ids["calendar_slot_id"],
                workspace_id=workspace.id,
                brand_id=ids["brand_id"],
                platform="instagram",
                starts_at=datetime.now(UTC),
                pillar="p",
                format="image",
                idea="i",
                why_now="w",
                cites_kind="season",
                cites_label="winter",
            )
        )
        if "{post_id}" not in path:
            return ids, "calendar_slots"
        ids["post_id"] = uuid.uuid4()
        await db.execute(
            insert(Base.metadata.tables["posts"]).values(
                id=ids["post_id"],
                workspace_id=workspace.id,
                brand_id=ids["brand_id"],
                slot_id=ids["calendar_slot_id"],
                status="needs_review",
            )
        )
        return ids, "posts"
    if "{asset_id}" not in path:
        return ids, "brands"
    ids["asset_id"] = uuid.uuid4()
    values = {"variant": "original", "type": "image", "source": "uploaded", "name": "a"}
    await db.execute(
        insert(Base.metadata.tables["assets"]).values(
            id=ids["asset_id"],
            workspace_id=workspace.id,
            brand_id=ids["brand_id"],
            ext="png",
            size_bytes=1,
            **values,
        )
    )
    return ids, "assets"


def id_of(ids: dict[str, Any], table: str) -> Any:
    return ids[table.removesuffix("s") + "_id"]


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
        assert got.json() == {
            "id": str(workspace.id),
            "name": "Nori Kitchen",
            "ai_images": "fallback_only",
            "auto_write": True,
            "monthly_budget_usd": None,
            "timezone": None,
            "banned_words": [],
            "text_route": None,
            "image_route": None,
        }
        renamed = await auth_client.patch(
            url, json={"name": "  Night Owl Group  "}, headers=headers
        )
        assert renamed.status_code == 200
        assert renamed.json() == {
            "id": str(workspace.id),
            "name": "Night Owl Group",
            "ai_images": "fallback_only",
            "auto_write": True,
            "monthly_budget_usd": None,
            "timezone": None,
            "banned_words": [],
            "text_route": None,
            "image_route": None,
        }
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
        assert got.json().keys() >= {"id", "name", "ai_images", "auto_write"}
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
        ids, table = await target_of(db_session, workspace, path)
        before = await row_of(db_session, table, id_of(ids, table))
        response = await auth_client.request(
            method, fill(path, ids), json={}, headers=as_(await sign_in("viewer"))
        )
        assert response.status_code == 403
        assert err(response)["code"] == "forbidden"
        assert await row_of(db_session, table, id_of(ids, table)) == before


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
        ids, table = await target_of(db_session, workspace, path)
        response = await auth_client.request(
            method, fill(path, ids), headers=as_(await sign_in(None)), json=body
        )
        assert response.status_code == 404
        assert err(response)["code"] == table.removesuffix("s") + "_not_found"


class TestFR_N2:
    async def test_fr_n2_17_default_patch_and_persist(
        self, auth_client: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        headers = as_(await sign_in("owner"))
        url = WS.format(workspace.id)
        assert (await auth_client.get(url, headers=headers)).json()["ai_images"] == "fallback_only"
        r = await auth_client.patch(url, json={"ai_images": "never"}, headers=headers)
        assert r.status_code == 200, r.text
        assert r.json() == {
            "id": str(workspace.id),
            "name": "Nori Kitchen",
            "ai_images": "never",
            "auto_write": True,
            "monthly_budget_usd": None,
            "timezone": None,
            "banned_words": [],
            "text_route": None,
            "image_route": None,
        }
        assert (await auth_client.get(url, headers=headers)).json()["ai_images"] == "never"
        assert await name_of(db_session, workspace.id) == "Nori Kitchen"
        r = await auth_client.patch(url, json={"name": "Renamed"}, headers=headers)
        assert r.json() == {
            "id": str(workspace.id),
            "name": "Renamed",
            "ai_images": "never",
            "auto_write": True,
            "monthly_budget_usd": None,
            "timezone": None,
            "banned_words": [],
            "text_route": None,
            "image_route": None,
        }

    async def test_fr_n2_17_editor_cannot_change_it(
        self, auth_client: AsyncClient, workspace: Any, sign_in: SignIn
    ) -> None:
        headers = as_(await sign_in("editor"))
        url = WS.format(workspace.id)
        r = await auth_client.patch(url, json={"ai_images": "never"}, headers=headers)
        assert r.status_code == 403
        assert err(r)["code"] == "forbidden"
        got = await auth_client.get(url, headers=headers)
        assert got.json()["ai_images"] == "fallback_only"

    @pytest.mark.parametrize("body", [{"ai_images": "sometimes"}, {}, {"surprise": 1}])
    async def test_fr_n2_17_invalid_patch_is_422(
        self,
        body: dict[str, Any],
        auth_client: AsyncClient,
        workspace: Any,
        sign_in: SignIn,
    ) -> None:
        headers = as_(await sign_in("owner"))
        r = await auth_client.patch(WS.format(workspace.id), json=body, headers=headers)
        assert r.status_code == 422
        assert err(r)["code"] == "validation_error"

    def test_fr_e1_18_new_routes_take_part_in_the_sweeps(self) -> None:
        assert ("POST", "/v1/calendar-slots/{calendar_slot_id}/generate") in WRITES
        assert ("GET", "/v1/posts/{post_id}") in SCOPED
        assert ("GET", "/v1/brands/{brand_id}/posts") in SCOPED


class TestFR_E1_AutoWrite:
    async def test_fr_e1_auto_write_is_on_by_default(
        self, auth_client: AsyncClient, workspace: Any, sign_in: SignIn
    ) -> None:
        got = await auth_client.get(WS.format(workspace.id), headers=as_(await sign_in("viewer")))
        assert got.json() == {
            "id": str(workspace.id),
            "name": "Nori Kitchen",
            "ai_images": "fallback_only",
            "auto_write": True,
            "monthly_budget_usd": None,
            "timezone": None,
            "banned_words": [],
            "text_route": None,
            "image_route": None,
        }

    @pytest.mark.parametrize("role", ["owner", "admin"])
    async def test_fr_e1_auto_write_owner_and_admin_can_switch_it_off(
        self, role: str, auth_client: AsyncClient, workspace: Any, sign_in: SignIn
    ) -> None:
        headers = as_(await sign_in(role))
        url = WS.format(workspace.id)
        r = await auth_client.patch(url, json={"auto_write": False}, headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()["auto_write"] is False
        assert (await auth_client.get(url, headers=headers)).json()["auto_write"] is False
        r = await auth_client.patch(url, json={"auto_write": True}, headers=headers)
        assert r.json()["auto_write"] is True

    @pytest.mark.parametrize("role", ["editor", "viewer"])
    async def test_fr_e1_auto_write_editor_and_viewer_get_403(
        self, role: str, auth_client: AsyncClient, workspace: Any, sign_in: SignIn
    ) -> None:
        headers = as_(await sign_in(role))
        url = WS.format(workspace.id)
        r = await auth_client.patch(url, json={"auto_write": False}, headers=headers)
        assert r.status_code == 403
        assert err(r)["code"] == "forbidden"
        assert (await auth_client.get(url, headers=headers)).json()["auto_write"] is True

    @pytest.mark.parametrize("body", [{"auto_write": "no"}, {"auto_write": None}, {}])
    async def test_fr_e1_auto_write_invalid_patch_is_422(
        self, body: dict[str, Any], auth_client: AsyncClient, workspace: Any, sign_in: SignIn
    ) -> None:
        headers = as_(await sign_in("owner"))
        r = await auth_client.patch(WS.format(workspace.id), json=body, headers=headers)
        assert r.status_code == 422
        assert err(r)["code"] == "validation_error"

    async def test_fr_e1_auto_write_sets_with_the_name(
        self, auth_client: AsyncClient, workspace: Any, sign_in: SignIn
    ) -> None:
        headers = as_(await sign_in("owner"))
        url = WS.format(workspace.id)
        r = await auth_client.patch(url, json={"name": "X", "auto_write": False}, headers=headers)
        assert r.status_code == 200, r.text
        assert (r.json()["name"], r.json()["auto_write"]) == ("X", False)


class TestFR_H6:
    def test_fr_h6_20_attempts_route_takes_part_in_the_sweeps(self) -> None:
        assert ("GET", "/v1/posts/{post_id}/attempts") in SCOPED

    def test_fr_h6_22_unpublish_route_takes_part_in_the_sweeps(self) -> None:
        assert ("POST", "/v1/posts/{post_id}/unpublish") in WRITES
        assert ("POST", "/v1/posts/{post_id}/unpublish") in SCOPED
