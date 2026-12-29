"""Social accounts (FR-H8, NFR-C1, NFR-S6): the hosted connect flow, sync and consent records,
on the committed engine with the app's FakeAggregator (app.state.aggregator.fake)."""

import asyncio
import importlib
import json
import os
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.security import hash_token
from tests.conftest import Committed
from tests.helpers import as_, client_for, make_app, sql, wait_until
from tests.integration.test_crawl_job import other_workspace

WEB = "http://localhost:5111"  # PUBLIC_WEB_URL's default
UNAVAILABLE = "Couldn't reach our publishing partner. Try again in a minute."
UNREADABLE = "This brand's publishing connection can't be read."
ITEM_KEYS = {"platform", "status", "handle", "connected_at"}


def mod(name: str) -> Any:
    return importlib.import_module(name)


def aad(brand_id: uuid.UUID) -> bytes:
    value: bytes = mod("app.domain.social_accounts").profile_key_aad(brand_id)
    return value


@pytest.fixture
async def social_app(committed: Committed) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    """The app in fake mode, its get_db on the committed engine (connect and sync commit)."""
    app = make_app()

    async def db() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(committed.engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[mod("app.db.session").get_db] = db
    async with client_for(app) as client:
        client.base_url = httpx.URL("https://test")
        yield app, client


async def new_brand(engine: AsyncEngine, workspace_id: uuid.UUID) -> uuid.UUID:
    async with AsyncSession(engine, expire_on_commit=False) as s:
        brand = mod("app.domain.brands").Brand(workspace_id=workspace_id, website_url=None)
        s.add(brand)
        await s.commit()
        return uuid.UUID(str(brand.id))


async def rows(engine: AsyncEngine, statement: str, **params: Any) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        result = await conn.execute(text(statement), params)
        return [dict(r._mapping) for r in result]


async def profile_of(engine: AsyncEngine, brand_id: uuid.UUID) -> dict[str, Any] | None:
    found = await rows(engine, "SELECT * FROM aggregator_profiles WHERE brand_id = :b", b=brand_id)
    assert len(found) <= 1
    return found[0] if found else None


async def accounts_of(engine: AsyncEngine, brand_id: uuid.UUID) -> list[dict[str, Any]]:
    return await rows(
        engine,
        "SELECT * FROM social_accounts WHERE brand_id = :b ORDER BY created_at, id",
        b=brand_id,
    )


async def user_of(engine: AsyncEngine, token: str) -> uuid.UUID:
    [row] = await rows(
        engine, "SELECT user_id FROM sessions WHERE token_hash = :h", h=hash_token(token)
    )
    return uuid.UUID(str(row["user_id"]))


async def store_profile(
    engine: AsyncEngine, workspace_id: uuid.UUID, brand_id: uuid.UUID, blob: bytes
) -> None:
    await sql(
        engine,
        "INSERT INTO aggregator_profiles (id, workspace_id, brand_id, profile_key) "
        "VALUES (gen_random_uuid(), :w, :b, :k)",
        w=workspace_id,
        b=brand_id,
        k=blob,
    )


def fake_of(app: FastAPI) -> Any:
    fake = app.state.aggregator.fake
    assert fake is not None
    return fake


def requests_to(app: FastAPI, path: str) -> list[httpx.Request]:
    return [r for r in fake_of(app).requests if r.url.path == path]


def creates(app: FastAPI) -> list[httpx.Request]:
    return requests_to(app, "/api/profiles/profile")


def err(response: httpx.Response) -> dict[str, Any]:
    error: dict[str, Any] = response.json()["error"]
    return error


class Api:
    def __init__(self, client: httpx.AsyncClient, brand_id: uuid.UUID) -> None:
        self.client, self.base = client, f"/v1/brands/{brand_id}/social-accounts"

    async def get(self, token: str) -> httpx.Response:
        return await self.client.get(self.base, headers=as_(token))

    async def connect(self, token: str, body: Any = None) -> httpx.Response:
        if body is None:
            return await self.client.post(f"{self.base}/connect", headers=as_(token))
        return await self.client.post(f"{self.base}/connect", json=body, headers=as_(token))

    async def sync(self, token: str) -> httpx.Response:
        return await self.client.post(f"{self.base}/sync", headers=as_(token))


async def plaintext_key(app: FastAPI, engine: AsyncEngine, brand_id: uuid.UUID) -> str:
    profile = await profile_of(engine, brand_id)
    assert profile is not None
    key: str = app.state.secret_box.decrypt(bytes(profile["profile_key"]), aad(brand_id))
    return key


def by_platform(response: httpx.Response) -> dict[str, dict[str, Any]]:
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [i["platform"] for i in items] == ["instagram", "facebook", "gbp", "linkedin"]
    assert all(set(i) == ITEM_KEYS for i in items)
    return {i["platform"]: i for i in items}


def at(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


class TestFR_H8:
    # AC 12: connect
    async def test_fr_h8_12_connect_returns_the_partner_url(
        self, committed: Committed, social_app: tuple[FastAPI, httpx.AsyncClient]
    ) -> None:
        app, client = social_app
        brand_id = await new_brand(committed.engine, committed.workspace_id)
        api, editor = Api(client, brand_id), await committed.sign_in("editor")
        response = await api.connect(editor)
        assert response.status_code == 200, response.text
        assert response.json() == {"url": f"{WEB}/settings/social-accounts?brand={brand_id}"}
        response = await api.connect(editor, {"return_to": "settings"})
        assert response.json() == {"url": f"{WEB}/settings/social-accounts?brand={brand_id}"}
        response = await api.connect(editor, {"return_to": "onboarding"})
        assert response.status_code == 200, response.text
        assert response.json() == {"url": f"{WEB}/onboarding?brand={brand_id}&step=accounts"}

    @pytest.mark.parametrize(
        "body",
        [
            {"return_to": "https://evil.example"},
            {"return_to": "settings", "redirect": "https://evil.example"},
            {"return_to": None},
        ],
        ids=["return_to_url", "unknown_field", "null"],
    )
    async def test_fr_h8_12_connect_rejects_other_bodies(
        self,
        committed: Committed,
        social_app: tuple[FastAPI, httpx.AsyncClient],
        body: dict[str, Any],
    ) -> None:
        app, client = social_app
        brand_id = await new_brand(committed.engine, committed.workspace_id)
        response = await Api(client, brand_id).connect(await committed.sign_in("editor"), body)
        assert response.status_code == 422, response.text
        assert err(response)["code"] == "validation_error"
        assert fake_of(app).requests == []
        assert await profile_of(committed.engine, brand_id) is None

    async def test_fr_h8_12_connect_creates_one_profile(
        self, committed: Committed, social_app: tuple[FastAPI, httpx.AsyncClient]
    ) -> None:
        app, client = social_app
        brand_id = await new_brand(committed.engine, committed.workspace_id)
        api, editor = Api(client, brand_id), await committed.sign_in("editor")
        assert (await api.connect(editor)).status_code == 200
        [create] = creates(app)
        assert create.method == "POST"
        assert json.loads(create.content) == {"title": str(brand_id)}
        assert (await api.connect(editor)).status_code == 200
        assert len(creates(app)) == 1
        profile = await profile_of(committed.engine, brand_id)
        assert profile is not None
        assert profile["workspace_id"] == committed.workspace_id
        assert profile["connect_requested_by_id"] == await user_of(committed.engine, editor)
        assert profile["connect_requested_at"] is not None

    async def test_fr_h8_12_concurrent_connects_create_one_profile(
        self, committed: Committed, social_app: tuple[FastAPI, httpx.AsyncClient]
    ) -> None:
        """Both connects wait on the brand's social_accounts lock (held here), then run one after
        the other: the second re-checks under the lock and finds the first one's profile."""
        app, client = social_app
        brand_id = await new_brand(committed.engine, committed.workspace_id)
        api, editor = Api(client, brand_id), await committed.sign_in("editor")
        key = mod("app.services.social_accounts").lock_key(brand_id)
        assert key == f"social_accounts:{brand_id}"

        async def waiting() -> bool:
            [row] = await rows(
                committed.engine,
                "SELECT count(*) AS n FROM pg_locks WHERE locktype = 'advisory' AND NOT granted "
                "AND objsubid = 1 "
                "AND ((classid::bigint << 32) | objid::bigint) = hashtextextended(:k, 0)",
                k=key,
            )
            return bool(row["n"] == 2)

        async with committed.engine.connect() as holder:
            await holder.begin()
            await holder.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": key}
            )
            tasks = [asyncio.create_task(api.connect(editor)) for _ in range(2)]
            try:
                await wait_until(waiting, timeout=10)
                assert creates(app) == []
            finally:
                await holder.rollback()
        first, second = await asyncio.wait_for(asyncio.gather(*tasks), 10)
        assert (first.status_code, second.status_code) == (200, 200)
        assert first.json() == second.json()
        assert len(creates(app)) == 1
        found = await rows(
            committed.engine, "SELECT id FROM aggregator_profiles WHERE brand_id = :b", b=brand_id
        )
        assert len(found) == 1

    async def test_fr_h8_12_connect_url_failure_keeps_the_profile(
        self,
        committed: Committed,
        social_app: tuple[FastAPI, httpx.AsyncClient],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        app, client = social_app
        brand_id = await new_brand(committed.engine, committed.workspace_id)
        api, editor = Api(client, brand_id), await committed.sign_in("editor")
        aggregator_error = mod("app.providers.aggregator.client").AggregatorError

        async def failing(*args: Any, **kwargs: Any) -> str:
            raise aggregator_error("aggregator_unavailable", True)

        monkeypatch.setattr(app.state.aggregator, "connect_url", failing)
        response = await api.connect(editor)
        assert response.status_code == 502, response.text
        assert (err(response)["code"], err(response)["message"]) == (
            "aggregator_unavailable",
            UNAVAILABLE,
        )
        assert await profile_of(committed.engine, brand_id) is not None
        assert len(creates(app)) == 1
        monkeypatch.undo()
        response = await api.connect(editor)
        assert response.status_code == 200, response.text
        assert len(creates(app)) == 1

    @pytest.mark.parametrize(
        "failure",
        [httpx.Response(500, text="boom"), httpx.ConnectError("refused")],
        ids=["500", "connection"],
    )
    async def test_fr_h8_12_connect_create_failure_is_502(
        self,
        committed: Committed,
        social_app: tuple[FastAPI, httpx.AsyncClient],
        failure: httpx.Response | Exception,
    ) -> None:
        app, client = social_app
        brand_id = await new_brand(committed.engine, committed.workspace_id)
        fake_of(app).fail_next.append(failure)
        response = await Api(client, brand_id).connect(await committed.sign_in("editor"))
        assert response.status_code == 502, response.text
        assert (err(response)["code"], err(response)["message"]) == (
            "aggregator_unavailable",
            UNAVAILABLE,
        )
        assert await profile_of(committed.engine, brand_id) is None

    # AC 14: permissions
    async def test_fr_h8_14_permissions_viewer_reads_only(
        self, committed: Committed, social_app: tuple[FastAPI, httpx.AsyncClient]
    ) -> None:
        app, client = social_app
        brand_id = await new_brand(committed.engine, committed.workspace_id)
        api, viewer = Api(client, brand_id), await committed.sign_in("viewer")
        assert (await api.get(viewer)).status_code == 200
        for response in (await api.connect(viewer), await api.sync(viewer)):
            assert response.status_code == 403, response.text
            assert err(response)["code"] == "forbidden"
        assert fake_of(app).requests == []
        assert await profile_of(committed.engine, brand_id) is None

    @pytest.mark.parametrize("role", ["editor", "admin", "owner"])
    async def test_fr_h8_14_permissions_editors_and_up_use_all_three(
        self, committed: Committed, social_app: tuple[FastAPI, httpx.AsyncClient], role: str
    ) -> None:
        _, client = social_app
        brand_id = await new_brand(committed.engine, committed.workspace_id)
        api, token = Api(client, brand_id), await committed.sign_in(role)
        for response in (await api.get(token), await api.connect(token), await api.sync(token)):
            assert response.status_code == 200, response.text

    async def test_fr_h8_14_permissions_foreign_brand_is_404(
        self, committed: Committed, social_app: tuple[FastAPI, httpx.AsyncClient]
    ) -> None:
        app, client = social_app
        editor = await committed.sign_in("editor")
        async with other_workspace(committed) as ws:
            foreign = await new_brand(committed.engine, ws)
            for brand_id in (foreign, uuid.uuid4()):
                api = Api(client, brand_id)
                for response in (await api.get(editor), await api.connect(editor)):
                    assert response.status_code == 404, response.text
                    assert err(response)["code"] == "brand_not_found"
                response = await api.sync(editor)
                assert response.status_code == 404, response.text
                assert err(response)["code"] == "brand_not_found"
            assert await profile_of(committed.engine, foreign) is None
        assert fake_of(app).requests == []

    # AC 19: an unreadable key
    @pytest.mark.parametrize("case", ["other_env_key", "bad_plaintext"])
    async def test_fr_h8_19_unreadable_key_is_409_on_sync_and_connect(
        self, committed: Committed, social_app: tuple[FastAPI, httpx.AsyncClient], case: str
    ) -> None:
        app, client = social_app
        brand_id = await new_brand(committed.engine, committed.workspace_id)
        if case == "other_env_key":
            box = mod("app.core.security").SecretBox(os.urandom(32))
            blob = box.encrypt(f"fake-profile-{uuid.uuid4().hex}", aad(brand_id))
        else:  # readable, but not a profile key: a header injection attempt
            blob = app.state.secret_box.encrypt("fake-profile-1\r\nX-Evil: 1", aad(brand_id))
        await store_profile(committed.engine, committed.workspace_id, brand_id, blob)
        api, editor = Api(client, brand_id), await committed.sign_in("editor")
        for response in (await api.sync(editor), await api.connect(editor)):
            assert response.status_code == 409, response.text
            assert (err(response)["code"], err(response)["message"]) == (
                "profile_key_unreadable",
                UNREADABLE,
            )
        assert fake_of(app).requests == []


class TestNFR_C1:
    # AC 13: sync and consent
    async def test_nfr_c1_13_sync_records_consent_from_the_connecting_member(
        self, committed: Committed, social_app: tuple[FastAPI, httpx.AsyncClient]
    ) -> None:
        app, client = social_app
        engine = committed.engine
        brand_id = await new_brand(engine, committed.workspace_id)
        api = Api(client, brand_id)
        token_a, token_b = await committed.sign_in("editor"), await committed.sign_in("editor")
        user_a, user_b = await user_of(engine, token_a), await user_of(engine, token_b)
        fake = fake_of(app)

        assert (await api.connect(token_a)).status_code == 200
        key = await plaintext_key(app, engine, brand_id)
        fake.linked[key] = {"instagram": "nori.kitchen", "facebook": "Nori Kitchen"}
        profile = await profile_of(engine, brand_id)
        assert profile is not None
        a_connected_at = profile["connect_requested_at"]

        synced = await api.sync(token_b)
        items = by_platform(synced)
        current = [r for r in await accounts_of(engine, brand_id) if r["disconnected_at"] is None]
        assert {r["platform"]: r["handle"] for r in current} == {
            "instagram": "nori.kitchen",
            "facebook": "Nori Kitchen",
        }
        assert {r["consented_by_id"] for r in current} == {user_a}
        assert {r["consented_at"] for r in current} == {a_connected_at}
        assert all(r["workspace_id"] == committed.workspace_id for r in current)

        listed = by_platform(await api.get(token_b))
        assert listed == items
        rows_by = {r["platform"]: r for r in current}
        for platform, handle in (("instagram", "nori.kitchen"), ("facebook", "Nori Kitchen")):
            assert listed[platform]["status"] == "connected"
            assert listed[platform]["handle"] == handle
            assert at(listed[platform]["connected_at"]) == rows_by[platform]["created_at"]
        assert listed["gbp"] == {
            "platform": "gbp",
            "status": "not_connected",
            "handle": None,
            "connected_at": None,
        }
        for user in (user_a, user_b):
            assert str(user) not in synced.text

        # B opens the partner page, then links GBP there.
        assert (await api.connect(token_b)).status_code == 200
        fake.linked[key]["gbp"] = "Nori Kitchen Paris"
        by_platform(await api.sync(token_b))
        current = [r for r in await accounts_of(engine, brand_id) if r["disconnected_at"] is None]
        consent = {r["platform"]: r["consented_by_id"] for r in current}
        assert consent == {"instagram": user_a, "facebook": user_a, "gbp": user_b}
        profile = await profile_of(engine, brand_id)
        assert profile is not None
        assert profile["connect_requested_by_id"] == user_b
        gbp = next(r for r in current if r["platform"] == "gbp")
        assert gbp["consented_at"] == profile["connect_requested_at"]

    async def test_nfr_c1_13_sync_unlink_relink_and_handle_change(
        self, committed: Committed, social_app: tuple[FastAPI, httpx.AsyncClient]
    ) -> None:
        app, client = social_app
        engine = committed.engine
        brand_id = await new_brand(engine, committed.workspace_id)
        api, editor = Api(client, brand_id), await committed.sign_in("editor")
        fake = fake_of(app)
        assert (await api.connect(editor)).status_code == 200
        key = await plaintext_key(app, engine, brand_id)
        fake.linked[key] = {"instagram": "nori.kitchen", "facebook": "Nori Kitchen"}
        by_platform(await api.sync(editor))
        [first_ig] = [
            r for r in await accounts_of(engine, brand_id) if r["platform"] == "instagram"
        ]

        del fake.linked[key]["instagram"]
        items = by_platform(await api.sync(editor))
        [closed] = [r for r in await accounts_of(engine, brand_id) if r["platform"] == "instagram"]
        assert closed["id"] == first_ig["id"]
        assert closed["disconnected_at"] is not None
        assert items["instagram"] == {
            "platform": "instagram",
            "status": "disconnected",
            "handle": "nori.kitchen",
            "connected_at": None,
        }
        assert by_platform(await api.get(editor))["instagram"]["status"] == "disconnected"

        fake.linked[key]["instagram"] = "nori.kitchen.paris"
        items = by_platform(await api.sync(editor))
        ig_rows = [r for r in await accounts_of(engine, brand_id) if r["platform"] == "instagram"]
        assert len(ig_rows) == 2
        assert ig_rows[0]["id"] == first_ig["id"]
        assert ig_rows[0]["disconnected_at"] == closed["disconnected_at"]
        assert ig_rows[1]["disconnected_at"] is None
        assert items["instagram"]["status"] == "connected"
        assert items["instagram"]["handle"] == "nori.kitchen.paris"
        assert at(items["instagram"]["connected_at"]) == ig_rows[1]["created_at"]

        [fb_before] = [
            r for r in await accounts_of(engine, brand_id) if r["platform"] == "facebook"
        ]
        fake.linked[key]["facebook"] = "Nori Kitchen Paris"
        items = by_platform(await api.sync(editor))
        [fb_after] = [r for r in await accounts_of(engine, brand_id) if r["platform"] == "facebook"]
        assert fb_after["id"] == fb_before["id"]
        assert fb_after["handle"] == "Nori Kitchen Paris"
        assert fb_after["disconnected_at"] is None
        assert items["facebook"]["handle"] == "Nori Kitchen Paris"

    async def test_nfr_c1_13_sync_without_a_profile_calls_nobody(
        self, committed: Committed, social_app: tuple[FastAPI, httpx.AsyncClient]
    ) -> None:
        app, client = social_app
        brand_id = await new_brand(committed.engine, committed.workspace_id)
        api, editor = Api(client, brand_id), await committed.sign_in("editor")
        items = by_platform(await api.sync(editor))
        assert {i["status"] for i in items.values()} == {"not_connected"}
        assert fake_of(app).requests == []
        assert await profile_of(committed.engine, brand_id) is None
        assert await accounts_of(committed.engine, brand_id) == []

    async def test_nfr_c1_13_sync_get_makes_no_aggregator_call(
        self, committed: Committed, social_app: tuple[FastAPI, httpx.AsyncClient]
    ) -> None:
        app, client = social_app
        brand_id = await new_brand(committed.engine, committed.workspace_id)
        api, editor = Api(client, brand_id), await committed.sign_in("editor")
        assert (await api.connect(editor)).status_code == 200
        before = len(fake_of(app).requests)
        items = by_platform(await api.get(editor))
        assert {i["status"] for i in items.values()} == {"not_connected"}
        assert len(fake_of(app).requests) == before

    async def test_nfr_c1_13_sync_failure_is_502(
        self, committed: Committed, social_app: tuple[FastAPI, httpx.AsyncClient]
    ) -> None:
        app, client = social_app
        brand_id = await new_brand(committed.engine, committed.workspace_id)
        api, editor = Api(client, brand_id), await committed.sign_in("editor")
        assert (await api.connect(editor)).status_code == 200
        fake_of(app).fail_next.append(httpx.Response(503, text="down"))
        response = await api.sync(editor)
        assert response.status_code == 502, response.text
        assert (err(response)["code"], err(response)["message"]) == (
            "aggregator_unavailable",
            UNAVAILABLE,
        )


class TestNFR_S6:
    # AC 15: encryption at rest
    async def test_nfr_s6_15_at_rest_the_profile_key_is_encrypted(
        self, committed: Committed, social_app: tuple[FastAPI, httpx.AsyncClient]
    ) -> None:
        app, client = social_app
        engine = committed.engine
        brand_id = await new_brand(engine, committed.workspace_id)
        api, editor = Api(client, brand_id), await committed.sign_in("editor")
        assert (await api.connect(editor)).status_code == 200
        profile = await profile_of(engine, brand_id)
        assert profile is not None
        stored = bytes(profile["profile_key"])
        assert stored[0] == 0x01
        key = app.state.secret_box.decrypt(stored, aad(brand_id))
        assert key.startswith("fake-profile-")
        assert key.encode() not in stored
        # The key the aggregator was given is the one stored, encrypted.
        [jwt] = requests_to(app, "/api/profiles/generateJWT")
        assert json.loads(jwt.content)["profileKey"] == key
        with pytest.raises(mod("app.core.security").SecretUnreadable):
            app.state.secret_box.decrypt(stored, aad(uuid.uuid4()))
