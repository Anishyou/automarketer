"""Unpublish from the post page (FR-H6): POST /v1/posts/{post_id}/unpublish and the attempts
list's `unpublishable`/`unpublished_at`, on the committed engine with the app's FakeAggregator
(app.state.aggregator.fake), as in test_social_accounts."""

import base64
import importlib
import json
import uuid
from datetime import datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool
from structlog.testing import capture_logs

from tests.conftest import Committed
from tests.helpers import SeededPost, as_, seed_post, sql
from tests.integration import test_social_accounts
from tests.integration.test_crawl_job import other_workspace
from tests.integration.test_publishing import one
from tests.integration.test_social_accounts import (
    aad,
    err,
    fake_of,
    rows,
    store_profile,
    user_of,
)

# The fixtures by name: pytest collects them from this module.
social_app = test_social_accounts.social_app

Env = tuple[FastAPI, httpx.AsyncClient]


def mod(name: str) -> Any:
    return importlib.import_module(name)


def rid() -> str:
    return "fake-post-" + uuid.uuid4().hex[:16]


def deletes(app: FastAPI) -> list[httpx.Request]:
    return [r for r in fake_of(app).requests if r.method == "DELETE"]


def code_156(wire: str = "facebook") -> httpx.Response:
    body = {"status": "error", "errors": [{"platform": wire, "code": 156, "message": "x"}]}
    return httpx.Response(400, json=body)


def when(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


async def add_attempt(
    engine: AsyncEngine,
    workspace_id: uuid.UUID,
    s: SeededPost,
    platform: str,
    *,
    status: str = "succeeded",
    via: bool = True,
    remote_id: str | None = "",
    export_key: str | None = None,
) -> dict[str, Any]:
    remote = rid() if remote_id == "" else remote_id
    attempt_id = uuid.uuid4()
    await sql(
        engine,
        "INSERT INTO publish_attempts (id, workspace_id, post_id, post_variant_id, platform, "
        "attempt_no, round, idempotency_key, status, remote_id, export_key, via_aggregator, "
        "finished_at) VALUES (:i, :w, :p, :v, :pl, 1, 1, :k, :st, :r, :e, :via, now())",
        i=attempt_id,
        w=workspace_id,
        p=s.post_id,
        v=s.variants[platform],
        pl=platform,
        k=f"{s.variants[platform]}:1",
        st=status,
        r=remote,
        e=export_key,
        via=via,
    )
    return {"id": attempt_id, "remote_id": remote}


async def live_post(
    committed: Committed, app: FastAPI, platforms: tuple[str, ...] = ("facebook",), **attempt: Any
) -> tuple[SeededPost, dict[str, dict[str, Any]], str]:
    """A published post with one succeeded aggregator attempt per platform and the brand's stored
    profile key; returns the post, its attempts by platform and the plaintext profile key."""
    s = await seed_post(
        committed.engine, committed.workspace_id, platforms=platforms, status="published"
    )
    key = f"fake-profile-{uuid.uuid4().hex}"
    await store_profile(
        committed.engine,
        committed.workspace_id,
        s.brand_id,
        app.state.secret_box.encrypt(key, aad(s.brand_id)),
    )
    attempts = {
        p: await add_attempt(committed.engine, committed.workspace_id, s, p, **attempt)
        for p in platforms
    }
    return s, attempts, key


async def attempt_row(engine: AsyncEngine, attempt_id: uuid.UUID) -> dict[str, Any] | None:
    return await one(engine, "SELECT * FROM publish_attempts WHERE id = :i", i=attempt_id)


async def unpublish(
    client: httpx.AsyncClient, token: str, post_id: Any, body: Any = None
) -> httpx.Response:
    payload = {"platform": "facebook"} if body is None else body
    return await client.post(f"/v1/posts/{post_id}/unpublish", json=payload, headers=as_(token))


async def attempts(client: httpx.AsyncClient, token: str, post_id: Any) -> dict[str, Any]:
    response = await client.get(f"/v1/posts/{post_id}/attempts", headers=as_(token))
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def other_engine(committed: Committed) -> AsyncEngine:
    """A pool of its own: its connections are never the app's, so its advisory locks are not
    re-entrant for the app (a session holds its own locks as often as it likes)."""
    return create_async_engine(committed.engine.url, poolclass=NullPool)


LOCK = "SELECT pg_try_advisory_lock(hashtextextended(:k, 0))"


async def lock_is_free(committed: Committed, post_id: uuid.UUID) -> bool:
    engine = other_engine(committed)
    try:
        async with engine.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            got = bool(await conn.scalar(text(LOCK), {"k": f"publish:{post_id}"}))
            if got:
                await conn.execute(
                    text("SELECT pg_advisory_unlock(hashtextextended(:k, 0))"),
                    {"k": f"publish:{post_id}"},
                )
            return got
    finally:
        await engine.dispose()


class TestFR_H6_Unpublish:
    # AC 13
    async def test_fr_h6_13_an_editor_removes_a_facebook_post(
        self, committed: Committed, social_app: Env
    ) -> None:
        app, client = social_app
        s, made, key = await live_post(committed, app)
        token = await committed.sign_in("editor")
        response = await unpublish(client, token, s.post_id)
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) == {"platform", "unpublished_at"}
        assert body["platform"] == "facebook"
        [request] = deletes(app)
        assert request.url.path == "/api/post"
        assert request.headers["profile-key"] == key
        assert json.loads(request.content) == {
            "id": made["facebook"]["remote_id"],
            "platforms": ["facebook"],
        }
        row = await attempt_row(committed.engine, made["facebook"]["id"])
        assert row is not None
        assert row["unpublished_at"] is not None
        assert row["unpublished_at"] == when(body["unpublished_at"])
        listed = await attempts(client, token, s.post_id)
        [item] = listed["items"]
        assert item["unpublishable"] is False
        assert when(item["unpublished_at"]) == row["unpublished_at"]
        assert listed["status"] == "published"  # the post itself is left alone

    async def test_fr_h6_13_a_gbp_post_goes_out_as_gmb(
        self, committed: Committed, social_app: Env
    ) -> None:
        app, client = social_app
        s, _, _ = await live_post(committed, app, ("gbp",))
        token = await committed.sign_in("editor")
        response = await unpublish(client, token, s.post_id, {"platform": "gbp"})
        assert response.status_code == 200, response.text
        [request] = deletes(app)
        assert json.loads(request.content)["platforms"] == ["gmb"]

    # AC 14
    async def test_fr_h6_14_repeating_the_call_sends_nothing_more(
        self, committed: Committed, social_app: Env
    ) -> None:
        app, client = social_app
        s, _, _ = await live_post(committed, app)
        token = await committed.sign_in("editor")
        first = await unpublish(client, token, s.post_id)
        again = await unpublish(client, token, s.post_id)
        assert (first.status_code, again.status_code) == (200, 200)
        assert again.json() == first.json()
        assert len(deletes(app)) == 1

    # AC 15
    async def test_fr_h6_15_a_live_instagram_post_is_not_unpublishable(
        self, committed: Committed, social_app: Env
    ) -> None:
        app, client = social_app
        s, _, _ = await live_post(committed, app, ("instagram",))
        token = await committed.sign_in("editor")
        response = await unpublish(client, token, s.post_id, {"platform": "instagram"})
        assert response.status_code == 409
        assert err(response)["code"] == "not_unpublishable"
        assert err(response)["message"] == (
            "We can't remove this post from Instagram. Delete it in the Instagram app."
        )
        assert deletes(app) == []

    async def test_fr_h6_15_an_exported_attempt_is_not_unpublishable(
        self, committed: Committed, social_app: Env
    ) -> None:
        app, client = social_app
        s, made, _ = await live_post(
            committed, app, ("facebook",), via=False, remote_id=None, export_key="exports/x.zip"
        )
        token = await committed.sign_in("editor")
        response = await unpublish(client, token, s.post_id)
        assert (response.status_code, err(response)["code"]) == (409, "not_unpublishable")
        assert deletes(app) == []
        row = await attempt_row(committed.engine, made["facebook"]["id"])
        assert row is not None
        assert row["unpublished_at"] is None

    @pytest.mark.parametrize("case", ["failed_attempt", "no_attempt", "other_platform_only"])
    async def test_fr_h6_15_no_succeeded_attempt_on_the_platform(
        self, committed: Committed, social_app: Env, case: str
    ) -> None:
        app, client = social_app
        if case == "failed_attempt":
            s, _, _ = await live_post(committed, app, status="failed")
        elif case == "no_attempt":
            s = await seed_post(
                committed.engine,
                committed.workspace_id,
                platforms=("facebook",),
                status="published",
            )
        else:
            s, _, _ = await live_post(committed, app, ("facebook", "gbp"))
            await sql(
                committed.engine,
                "UPDATE publish_attempts SET status = 'failed' "
                "WHERE post_id = :p AND platform = 'facebook'",
                p=s.post_id,
            )
        token = await committed.sign_in("editor")
        response = await unpublish(client, token, s.post_id)
        assert (response.status_code, err(response)["code"]) == (409, "not_unpublishable")
        assert deletes(app) == []

    @pytest.mark.parametrize(
        "body", [{"platform": "tiktok"}, {"platform": "facebook", "extra": 1}, {}]
    )
    async def test_fr_h6_15_a_bad_body_is_a_validation_error(
        self, committed: Committed, social_app: Env, body: dict[str, Any]
    ) -> None:
        app, client = social_app
        s, _, _ = await live_post(committed, app)
        token = await committed.sign_in("editor")
        response = await unpublish(client, token, s.post_id, body)
        assert response.status_code == 422
        assert err(response)["code"] == "validation_error"
        assert deletes(app) == []

    async def test_fr_h6_15_a_viewer_is_forbidden(
        self, committed: Committed, social_app: Env
    ) -> None:
        app, client = social_app
        s, made, _ = await live_post(committed, app)
        response = await unpublish(client, await committed.sign_in("viewer"), s.post_id)
        assert (response.status_code, err(response)["code"]) == (403, "forbidden")
        assert deletes(app) == []
        row = await attempt_row(committed.engine, made["facebook"]["id"])
        assert row is not None
        assert row["unpublished_at"] is None

    async def test_fr_h6_15_another_workspaces_post_is_not_found(
        self, committed: Committed, social_app: Env
    ) -> None:
        app, client = social_app
        async with other_workspace(committed) as ws:
            s = await seed_post(committed.engine, ws, platforms=("facebook",), status="published")
            await add_attempt(committed.engine, ws, s, "facebook")
            token = await committed.sign_in("owner")
            response = await unpublish(client, token, s.post_id)
        assert (response.status_code, err(response)["code"]) == (404, "post_not_found")
        assert deletes(app) == []
        unknown = await unpublish(client, token, uuid.uuid4())
        assert (unknown.status_code, err(unknown)["code"]) == (404, "post_not_found")

    # AC 16
    async def test_fr_h6_16_without_a_profile_it_is_account_disconnected(
        self, committed: Committed, social_app: Env
    ) -> None:
        app, client = social_app
        s, made, _ = await live_post(committed, app)
        await sql(
            committed.engine, "DELETE FROM aggregator_profiles WHERE brand_id = :b", b=s.brand_id
        )
        response = await unpublish(client, await committed.sign_in("editor"), s.post_id)
        assert (response.status_code, err(response)["code"]) == (409, "account_disconnected")
        assert err(response)["message"] == (
            "Facebook is no longer connected. Reconnect it in Settings, Social accounts."
        )
        assert deletes(app) == []
        row = await attempt_row(committed.engine, made["facebook"]["id"])
        assert row is not None
        assert row["unpublished_at"] is None

    @pytest.mark.parametrize(
        ("answer", "status", "code"),
        [
            (httpx.Response(500, text="boom"), 502, "aggregator_unavailable"),
            (code_156(), 502, "account_disconnected"),
        ],
        ids=["partner_500", "partner_156"],
    )
    async def test_fr_h6_16_a_partner_error_is_a_502_and_leaves_the_post_live(
        self,
        committed: Committed,
        social_app: Env,
        answer: httpx.Response,
        status: int,
        code: str,
    ) -> None:
        app, client = social_app
        s, made, _ = await live_post(committed, app)
        fake_of(app).fail_next.append(answer)
        response = await unpublish(client, await committed.sign_in("editor"), s.post_id)
        assert (response.status_code, err(response)["code"]) == (status, code)
        row = await attempt_row(committed.engine, made["facebook"]["id"])
        assert row is not None
        assert row["unpublished_at"] is None

    # AC 17
    async def test_fr_h6_17_a_publish_run_holding_the_lock_makes_it_busy(
        self, committed: Committed, social_app: Env
    ) -> None:
        app, client = social_app
        s, made, _ = await live_post(committed, app)
        token = await committed.sign_in("editor")
        engine = other_engine(committed)
        try:
            async with engine.connect() as conn:
                conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
                await conn.execute(
                    text("SELECT pg_advisory_lock(hashtextextended(:k, 0))"),
                    {"k": f"publish:{s.post_id}"},
                )
                response = await unpublish(client, token, s.post_id)
                await conn.execute(
                    text("SELECT pg_advisory_unlock(hashtextextended(:k, 0))"),
                    {"k": f"publish:{s.post_id}"},
                )
        finally:
            await engine.dispose()
        assert (response.status_code, err(response)["code"]) == (409, "publish_busy")
        assert deletes(app) == []
        row = await attempt_row(committed.engine, made["facebook"]["id"])
        assert row is not None
        assert row["unpublished_at"] is None

    async def test_fr_h6_17_the_lock_is_released_after_a_success_and_after_a_502(
        self, committed: Committed, social_app: Env
    ) -> None:
        app, client = social_app
        token = await committed.sign_in("editor")
        ok, _, _ = await live_post(committed, app)
        assert (await unpublish(client, token, ok.post_id)).status_code == 200
        assert await lock_is_free(committed, ok.post_id)
        bad, _, _ = await live_post(committed, app)
        fake_of(app).fail_next.append(httpx.Response(500, text="boom"))
        assert (await unpublish(client, token, bad.post_id)).status_code == 502
        assert await lock_is_free(committed, bad.post_id)
        repeat = await unpublish(client, token, ok.post_id)  # already removed: no partner call
        assert repeat.status_code == 200
        assert await lock_is_free(committed, ok.post_id)

    # AC 18
    async def test_fr_h6_18_an_unpublish_that_lands_meanwhile_gives_its_stored_value(
        self, committed: Committed, social_app: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, client = social_app
        s, made, _ = await live_post(committed, app)
        token = await committed.sign_in("editor")
        cls = mod("app.providers.publishers.aggregator").AggregatorPublisher
        original = cls.delete

        async def wrapped(self: Any, *args: Any, **kwargs: Any) -> None:
            await original(self, *args, **kwargs)
            await sql(
                committed.engine,
                "UPDATE publish_attempts SET unpublished_at = '2026-01-02T03:04:05+00:00' "
                "WHERE id = :i",
                i=made["facebook"]["id"],
            )

        monkeypatch.setattr(cls, "delete", wrapped)
        response = await unpublish(client, token, s.post_id)
        assert response.status_code == 200, response.text
        assert when(response.json()["unpublished_at"]) == when("2026-01-02T03:04:05+00:00")
        assert len(deletes(app)) == 1

    async def test_fr_h6_18_an_attempt_deleted_meanwhile_is_not_found(
        self, committed: Committed, social_app: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, client = social_app
        s, made, _ = await live_post(committed, app)
        token = await committed.sign_in("editor")
        cls = mod("app.providers.publishers.aggregator").AggregatorPublisher
        original = cls.delete

        async def wrapped(self: Any, *args: Any, **kwargs: Any) -> None:
            await original(self, *args, **kwargs)
            await sql(
                committed.engine,
                "DELETE FROM publish_attempts WHERE id = :i",
                i=made["facebook"]["id"],
            )

        monkeypatch.setattr(cls, "delete", wrapped)
        response = await unpublish(client, token, s.post_id)
        assert (response.status_code, err(response)["code"]) == (404, "post_not_found")
        assert len(deletes(app)) == 1

    # AC 19
    async def test_fr_h6_19_the_log_names_the_post_and_hides_the_partner_ids(
        self, committed: Committed, social_app: Env
    ) -> None:
        app, client = social_app
        s, made, key = await live_post(committed, app)
        token = await committed.sign_in("editor")
        [profile] = await rows(
            committed.engine,
            "SELECT profile_key FROM aggregator_profiles WHERE brand_id = :b",
            b=s.brand_id,
        )
        blob = bytes(profile["profile_key"])
        with capture_logs() as logs:
            response = await unpublish(client, token, s.post_id)
        assert response.status_code == 200
        [event] = [e for e in logs if e["event"] == "post_unpublished"]
        assert set(event) - {"event", "log_level"} == {"post_id", "platform", "user_id"}
        assert str(event["post_id"]) == str(s.post_id)
        assert event["platform"] == "facebook"
        assert str(event["user_id"]) == str(await user_of(committed.engine, token))
        secrets = [made["facebook"]["remote_id"], key, base64.b64encode(blob).decode(), blob.hex()]
        for entry in logs:
            for value in entry.values():
                for secret in secrets:
                    assert secret not in str(value), (entry["event"], secret)

    # AC 20
    async def test_fr_h6_20_unpublishable_only_for_a_live_aggregator_facebook_or_gbp_post(
        self, committed: Committed, social_app: Env
    ) -> None:
        app, client = social_app
        token = await committed.sign_in("viewer")
        engine, ws = committed.engine, committed.workspace_id
        s, _, _ = await live_post(committed, app, ("instagram", "facebook", "gbp"))
        listed = await attempts(client, token, s.post_id)
        by = {i["platform"]: i for i in listed["items"]}
        assert {p: i["unpublishable"] for p, i in by.items()} == {
            "instagram": False,
            "facebook": True,
            "gbp": True,
        }
        assert all(i["unpublished_at"] is None for i in listed["items"])
        # an export: no remote id, an export key
        keys = mod("app.providers.storage.keys")
        x = await seed_post(engine, ws, platforms=("linkedin",), status="exported")
        export_key = keys.export_key(ws, x.brand_id, x.variants["linkedin"])
        await add_attempt(
            engine, ws, x, "linkedin", via=False, remote_id=None, export_key=export_key
        )
        [item] = (await attempts(client, token, x.post_id))["items"]
        assert (item["unpublishable"], item["unpublished_at"]) == (False, None)
        # one condition short each
        shorts: dict[str, dict[str, Any]] = {
            "failed": {"status": "failed"},
            "not_via_aggregator": {"via": False},
            "no_remote_id": {"remote_id": None},
        }
        for name, change in shorts.items():
            y = await seed_post(engine, ws, platforms=("facebook",), status="published")
            await add_attempt(engine, ws, y, "facebook", **change)
            [item] = (await attempts(client, token, y.post_id))["items"]
            assert item["unpublishable"] is False, name
        z, made, _ = await live_post(committed, app)
        await sql(
            engine,
            "UPDATE publish_attempts SET unpublished_at = now() WHERE id = :i",
            i=made["facebook"]["id"],
        )
        [item] = (await attempts(client, token, z.post_id))["items"]
        assert item["unpublishable"] is False
        assert item["unpublished_at"] is not None
