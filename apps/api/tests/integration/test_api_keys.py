"""API keys (FR-A4): create once, list, revoke, bearer authentication and the per-key request limit
(NFR-S7)."""

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_token
from app.domain.accounts import ApiKey, Membership, Role, Workspace
from app.main import app
from app.services import api_keys, rate_limit
from tests.api.test_route_protection import MUTATING, PUBLIC, SESSION_ONLY, operations
from tests.helpers import SignIn, as_
from tests.integration.test_permissions import SCOPED, WRITES, fill, id_of, row_of, target_of

KEY_ROUTES = {
    ("GET", "/v1/workspaces/{workspace_id}/api-keys"),
    ("POST", "/v1/workspaces/{workspace_id}/api-keys"),
    ("DELETE", "/v1/api-keys/{api_key_id}"),
}


def bearer(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


class Keys:
    """The key routes of one workspace, called by one signed-in user."""

    def __init__(self, client: AsyncClient, workspace_id: uuid.UUID, token: str) -> None:
        self.client = client
        self.workspace = f"/v1/workspaces/{workspace_id}"
        self.url = f"{self.workspace}/api-keys"
        self.headers = as_(token)

    async def post(self, **body: Any) -> Response:
        return await self.client.post(self.url, json=body, headers=self.headers)

    async def create(self, role: str = "editor") -> dict[str, Any]:
        response = await self.post(name="Booking system", role=role)
        assert response.status_code == 201, response.text
        created: dict[str, Any] = response.json()
        return created

    async def items(self) -> list[dict[str, Any]]:
        response = await self.client.get(self.url, headers=self.headers)
        assert response.status_code == 200, response.text
        items: list[dict[str, Any]] = response.json()["items"]
        return items


@pytest.fixture
async def keys(auth_client: AsyncClient, workspace: Any, sign_in: SignIn) -> Keys:
    return Keys(auth_client, workspace.id, await sign_in("owner"))


class TestFR_A4:
    async def test_fr_a4_the_key_is_shown_once_and_stored_as_its_sha256(
        self, keys: Keys, db_session: AsyncSession, capsys: pytest.CaptureFixture[str]
    ) -> None:
        response = await keys.post(name="  Booking system ", role="editor")
        assert response.status_code == 201
        created = response.json()
        secret = created["key"]
        assert re.fullmatch(r"am_live_[0-9a-f]{48}", secret)
        assert created["prefix"] == secret[:12]
        assert (created["name"], created["role"]) == ("Booking system", "editor")
        row = (await db_session.execute(select(ApiKey.__table__))).one()
        assert row.key_hash == hash_token(secret)
        assert secret not in str(tuple(row))
        await keys.client.get(keys.workspace, headers=bearer(secret))
        listed = await keys.client.get(keys.url, headers=keys.headers)
        assert secret not in listed.text
        assert row.key_hash not in listed.text + response.text
        logged = capsys.readouterr()
        assert "api_key_created" in logged.out
        assert secret[12:] not in logged.out + logged.err

    async def test_fr_a4_the_list_shows_prefix_role_creator_and_last_use(self, keys: Keys) -> None:
        first = await keys.create("viewer")
        second = await keys.create("admin")
        newest, oldest = await keys.items()
        assert (newest["id"], oldest["id"]) == (second["id"], first["id"])
        assert set(oldest) == {
            "id",
            "name",
            "prefix",
            "role",
            "created_at",
            "last_used_at",
            "created_by",
        }
        assert (oldest["prefix"], oldest["role"]) == (first["prefix"], "viewer")
        assert oldest["created_by"].endswith("@example.com")
        assert oldest["last_used_at"] is None
        used = await keys.client.get(keys.workspace, headers=bearer(first["key"]))
        assert used.status_code == 200
        newest, oldest = await keys.items()
        assert newest["last_used_at"] is None
        assert oldest["last_used_at"] is not None

    async def test_fr_a4_last_use_is_written_at_most_once_a_minute(
        self, keys: Keys, db_session: AsyncSession
    ) -> None:
        created = await keys.create()

        async def use(ago: timedelta) -> bool:
            at = datetime.now(UTC) - ago
            await db_session.execute(update(ApiKey).values(last_used_at=at))
            await keys.client.get(keys.workspace, headers=bearer(created["key"]))
            stored = await db_session.scalar(text("SELECT last_used_at FROM api_keys"))
            assert stored is not None
            return bool(stored != at)

        assert not await use(timedelta(seconds=30))
        assert await use(timedelta(seconds=90))

    async def test_fr_a4_a_revoked_key_stops_at_once_and_leaves_the_list(self, keys: Keys) -> None:
        created, other = await keys.create(), await keys.create()
        url = f"/v1/api-keys/{created['id']}"
        for _ in range(2):  # a repeat changes nothing
            revoked = await keys.client.delete(url, headers=keys.headers)
            assert revoked.status_code == 204
        refused = await keys.client.get(keys.workspace, headers=bearer(created["key"]))
        assert code(refused) == (401, "unauthenticated")
        assert [k["id"] for k in await keys.items()] == [other["id"]]
        still = await keys.client.get(keys.workspace, headers=bearer(other["key"]))
        assert still.status_code == 200

    @pytest.mark.parametrize("role", ["admin", "editor", "viewer"])
    async def test_fr_a4_a_key_acts_with_its_role(self, role: str, keys: Keys) -> None:
        headers = bearer((await keys.create(role))["key"])
        assert (await keys.client.get(keys.workspace, headers=headers)).status_code == 200
        renamed = await keys.client.patch(keys.workspace, json={"name": "New"}, headers=headers)
        assert renamed.status_code == (200 if role == "admin" else 403)

    async def test_fr_a4_a_key_never_does_more_than_its_creator_may(
        self, keys: Keys, db_session: AsyncSession, workspace: Any
    ) -> None:
        headers = bearer((await keys.create("admin"))["key"])
        await db_session.execute(update(Membership).values(role=Role.viewer))
        renamed = await keys.client.patch(keys.workspace, json={"name": "New"}, headers=headers)
        assert code(renamed) == (403, "forbidden")
        await db_session.execute(text("DELETE FROM memberships"))
        gone = await keys.client.get(keys.workspace, headers=headers)
        assert code(gone) == (404, "workspace_not_found")

    @pytest.mark.parametrize(("method", "path"), WRITES)
    async def test_fr_a4_a_viewer_key_gets_403_on_every_write(
        self, method: str, path: str, keys: Keys, db_session: AsyncSession, workspace: Any
    ) -> None:
        headers = bearer((await keys.create("viewer"))["key"])
        ids, table = await target_of(db_session, workspace, path)
        before = await row_of(db_session, table, id_of(ids, table))
        response = await keys.client.request(method, fill(path, ids), json={}, headers=headers)
        assert code(response) == (403, "forbidden")
        assert await row_of(db_session, table, id_of(ids, table)) == before

    @pytest.mark.parametrize(("method", "path"), sorted(set(SCOPED) - KEY_ROUTES))
    async def test_fr_a4_a_key_gets_404_on_every_route_of_another_workspace(
        self, method: str, path: str, keys: Keys, db_session: AsyncSession
    ) -> None:
        headers = bearer((await keys.create("admin"))["key"])
        other = Workspace(name="Other")
        db_session.add(other)
        await db_session.flush()
        ids, table = await target_of(db_session, other, path)
        response = await keys.client.request(
            method,
            fill(path, ids),
            json={} if method in MUTATING else None,
            headers=headers,
        )
        assert code(response) == (404, table.removesuffix("s") + "_not_found")

    async def test_fr_a4_a_key_reaches_only_its_own_workspace(
        self, keys: Keys, db_session: AsyncSession
    ) -> None:
        """Even when its creator belongs to the other workspace too."""
        headers = bearer((await keys.create("admin"))["key"])
        other = uuid.uuid4()
        await db_session.execute(
            text("INSERT INTO workspaces (id, name) VALUES (:i, 'Other')"), {"i": other}
        )
        creator = await db_session.scalar(select(ApiKey.created_by))
        assert creator is not None
        db_session.add(Membership(workspace_id=other, user_id=creator, role=Role.owner))
        await db_session.flush()
        theirs = f"/v1/workspaces/{other}"
        assert (await keys.client.get(theirs, headers=keys.headers)).status_code == 200
        assert code(await keys.client.get(theirs, headers=headers)) == (404, "workspace_not_found")

    async def test_fr_a4_a_key_cannot_manage_keys_or_act_as_a_session(self, keys: Keys) -> None:
        created = await keys.create("admin")
        ids = {"workspace_id": keys.workspace.rsplit("/", 1)[1], "api_key_id": created["id"]}
        for method, path in KEY_ROUTES:
            response = await keys.client.request(
                method,
                path.format(**ids),
                json={"name": "More", "role": "admin"} if method == "POST" else None,
                headers=bearer(created["key"]),
            )
            assert code(response) == (403, "forbidden"), (method, path)
        for method, path in SESSION_ONLY:
            response = await keys.client.request(method, path, headers=bearer(created["key"]))
            assert code(response) == (401, "unauthenticated"), (method, path)
        assert len(await keys.items()) == 1

    @pytest.mark.parametrize("role", ["editor", "viewer"])
    async def test_fr_a4_only_owners_and_admins_manage_keys(
        self, role: str, keys: Keys, sign_in: SignIn
    ) -> None:
        created = await keys.create()
        headers = as_(await sign_in(role))
        body = {"name": "Mine", "role": "viewer"}
        for response in (
            await keys.client.get(keys.url, headers=headers),
            await keys.client.post(keys.url, json=body, headers=headers),
            await keys.client.delete(f"/v1/api-keys/{created['id']}", headers=headers),
        ):
            assert code(response) == (403, "forbidden")

    async def test_fr_a4_a_wrong_key_is_401_even_beside_a_good_cookie(self, keys: Keys) -> None:
        for secret in ("am_live_" + "0" * 48, "nonsense", hash_token("x")):
            headers = keys.headers | bearer(secret)
            response = await keys.client.get(keys.workspace, headers=headers)
            assert code(response) == (401, "unauthenticated")

    async def test_fr_a4_another_authorization_scheme_leaves_the_cookie_in_charge(
        self, keys: Keys
    ) -> None:
        headers = keys.headers | {"Authorization": "Basic YTpi"}
        assert (await keys.client.get(keys.workspace, headers=headers)).status_code == 200

    @pytest.mark.parametrize(
        "body",
        [
            {"name": " ", "role": "editor"},
            {"name": "x" * 101, "role": "editor"},
            {"name": "a\x00b", "role": "editor"},
            {"name": "Key", "role": "owner"},
            {"name": "Key"},
            {"name": "Key", "role": "editor", "key": "am_live_mine"},
        ],
    )
    async def test_fr_a4_invalid_keys_are_422(self, body: dict[str, Any], keys: Keys) -> None:
        assert code(await keys.post(**body)) == (422, "validation_error")
        assert await keys.items() == []

    async def test_fr_a4_a_workspace_has_a_limited_number_of_active_keys(
        self, keys: Keys, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(api_keys, "MAX_KEYS", 2)
        first = await keys.create()
        await keys.create()
        over = await keys.post(name="Third", role="viewer")
        assert code(over) == (409, "too_many_api_keys")
        await keys.client.delete(f"/v1/api-keys/{first['id']}", headers=keys.headers)
        await keys.create()

    async def test_fr_a4_work_done_with_a_key_is_recorded_as_its_creators(
        self, keys: Keys, db_session: AsyncSession
    ) -> None:
        """The key stands for the member who created it wherever a user id is stored."""
        created = await keys.create("editor")
        brand = uuid.uuid4()
        await db_session.execute(
            text("INSERT INTO brands (id, workspace_id) VALUES (:b, :w)"),
            {"b": brand, "w": keys.workspace.rsplit("/", 1)[1]},
        )
        response = await keys.client.post(
            f"/v1/brands/{brand}/photo-requests",
            json={"email": "cafe@example.com", "brand_name": "Nori Kitchen"},
            headers=bearer(created["key"]),
        )
        assert response.status_code == 201, response.text
        by = await db_session.scalar(
            text("SELECT created_by FROM photo_requests WHERE id = :i"),
            {"i": response.json()["id"]},
        )
        key_id = uuid.UUID(created["id"])
        assert by == await db_session.scalar(select(ApiKey.created_by).where(ApiKey.id == key_id))


class TestNFR_S7:
    async def test_nfr_s7_each_key_has_its_own_bucket(
        self, keys: Keys, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        first, second = await keys.create(), await keys.create()
        monkeypatch.setattr(rate_limit, "REQUEST_BUCKET_CAPACITY", 2)
        monkeypatch.setattr(rate_limit, "REQUEST_BUCKET_INTERVAL", timedelta(minutes=1))
        for _ in range(2):
            ok = await keys.client.get(keys.workspace, headers=bearer(first["key"]))
            assert ok.status_code == 200
        over = await keys.client.get(keys.workspace, headers=bearer(first["key"]))
        assert code(over) == (429, "rate_limited")
        assert int(over.headers["Retry-After"]) > 0
        other = await keys.client.get(keys.workspace, headers=bearer(second["key"]))
        assert other.status_code == 200

    async def test_nfr_s7_every_route_a_key_can_call_is_limited(
        self, keys: Keys, db_session: AsyncSession
    ) -> None:
        created = await keys.create()
        await keys.client.get(keys.workspace, headers=bearer(created["key"]))
        burst = rate_limit.REQUEST_BUCKET_CAPACITY * rate_limit.REQUEST_BUCKET_INTERVAL
        await db_session.execute(
            text("UPDATE rate_limits SET window_start = now() + :burst WHERE key = :k"),
            {"burst": burst, "k": f"requests:key:{created['id']}"},
        )
        unlimited = []
        for method, path in set(operations(app)) - PUBLIC - SESSION_ONLY:
            url = re.sub(r"\{[^}]+\}", lambda _: str(uuid.uuid4()), path)
            response = await keys.client.request(
                method,
                url,
                json={} if method in MUTATING else None,
                headers=bearer(created["key"]),
            )
            if response.status_code != 429 or "Retry-After" not in response.headers:
                unlimited.append((method, path, response.status_code))
        assert unlimited == []
