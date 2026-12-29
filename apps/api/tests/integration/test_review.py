"""Review queue API (FR-G1..G4): the queue, approve, reject with regeneration, edits as
ReviewEvents, undo, retry and bulk approve, and the review_check / post_regeneration jobs."""

import asyncio
import importlib
import json
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import Committed
from tests.helpers import add_job, as_, client_for, job_row, make_app, make_worker, sql
from tests.integration.test_brand_profile import profile, seed
from tests.integration.test_brand_safety_gate import Net
from tests.integration.test_calendar import Env, rows, scalar
from tests.integration.test_crawl_job import HOME, make_brand, other_workspace
from tests.integration.test_post_generation import (
    Rig,
    add_asset,
    add_post,
    add_slot,
    canned_copy,
    flag_keys,
    go,
)
from tests.integration.test_webhooks import add_hook, announced

RECHECK = "recheck_pending"
RECHECK_MESSAGE = "Checking your changes. Try again in a moment."
OLD_TEXT = "Eighteen hours in the pot.\n\nBook a counter seat."
OLD_TAGS = ["norikitchen", "handrolls", "ramen", "tonkotsu", "lunchtime"]
OLD_ALT = "A bowl of ramen on a wooden counter"
OLD_COMMENT = "Ask for extra chilli oil."
UNSET: Any = object()


def review() -> Any:
    return importlib.import_module("app.services.review")


def pg() -> Any:
    return importlib.import_module("app.services.post_generation")


def gate_mod() -> Any:
    return importlib.import_module("app.services.compliance.gate")


def flag(code: str, level: str = "warn", message: str = "A note.") -> dict[str, Any]:
    return {"level": level, "code": code, "message": message, "match": None}


NO_VISUAL = flag("no_visual", "block", "This post has no image.")


@pytest.fixture
async def env(committed: Committed) -> AsyncIterator[Env]:
    app = make_app()

    async def override() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(committed.engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[importlib.import_module("app.db.session").get_db] = override
    async with client_for(app) as client:
        client.base_url = httpx.URL("https://test")
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        yield Env(committed, client, await committed.sign_in("editor"), brand_id)


@pytest.fixture
def rig(committed: Committed, tmp_path: Path) -> Rig:
    return Rig(committed, tmp_path)


async def ready(env: Env, **changes: Any) -> None:
    """A brand profile (with `changes`) and a saved strategy, for the worker tests."""
    await seed(env.c, env.brand_id, profile(**changes))
    await env.save_strategy()


async def photo(
    env: Env, rig: Rig, *, source: str = "uploaded", alt: str = "", colour: str = "red"
) -> uuid.UUID:
    asset_id, _ = await add_asset(env, rig, colour, source=source)
    await sql(env.c.engine, "UPDATE assets SET alt_text = :a WHERE id = :i", a=alt, i=asset_id)
    return asset_id


async def raw_asset(
    env: Env, workspace_id: uuid.UUID, brand_id: uuid.UUID, alt: str = "Fine alt"
) -> uuid.UUID:
    """An image asset of any brand, without stored bytes (for the refused cases)."""
    assets = importlib.import_module("app.domain.assets")
    asset = assets.Asset(
        workspace_id=workspace_id,
        brand_id=brand_id,
        parent_id=None,
        variant="original",
        type="image",
        source="uploaded",
        name="a",
        ext="png",
        size_bytes=1,
        width=16,
        height=16,
        alt_text=alt,
    )
    async with AsyncSession(env.c.engine, expire_on_commit=False) as s:
        s.add(asset)
        await s.commit()
    return uuid.UUID(str(asset.id))


async def make_post(
    env: Env,
    *,
    platform: str = "instagram",
    status: str = "needs_review",
    flags: list[dict[str, Any]] | None = None,
    asset_id: uuid.UUID | None = None,
    source: str | None = None,
    days: int = 3,
    workspace_id: uuid.UUID | None = None,
    brand_id: uuid.UUID | None = None,
    text: str = OLD_TEXT,
    hashtags: Any = UNSET,
    first_comment: Any = UNSET,
    alt_text: str = OLD_ALT,
    extra_platforms: tuple[str, ...] = (),
) -> uuid.UUID:
    """A post on a new slot with one variant per platform, written directly."""
    posts = importlib.import_module("app.domain.posts")
    slot = await add_slot(env, platform, days=days, workspace_id=workspace_id, brand_id=brand_id)
    post_id = await add_post(env, slot, status, workspace_id=workspace_id, brand_id=brand_id)
    async with AsyncSession(env.c.engine) as s:
        for p in (platform, *extra_platforms):
            s.add(
                posts.PostVariant(
                    workspace_id=workspace_id or env.c.workspace_id,
                    post_id=post_id,
                    platform=p,
                    text=text,
                    hashtags=(
                        ([] if p == "gbp" else list(OLD_TAGS)) if hashtags is UNSET else hashtags
                    ),
                    alt_text=alt_text,
                    first_comment=(
                        (OLD_COMMENT if p == "instagram" else None)
                        if first_comment is UNSET
                        else first_comment
                    ),
                    link=None if p == "instagram" else HOME,
                    language="en",
                    visual_source=source or ("none" if asset_id is None else "uploaded"),
                    asset_id=asset_id,
                    ai_generated=source == "generated",
                    visual_reason="Real photo.",
                    review_flags=list(flags or []),
                )
            )
        await s.commit()
    return post_id


async def with_photo(env: Env, rig: Rig, **kw: Any) -> uuid.UUID:
    return await make_post(env, asset_id=await photo(env, rig, alt=OLD_ALT), **kw)


async def call(
    env: Env, method: str, path: str, body: Any = None, token: str | None = None
) -> httpx.Response:
    return await env.client.request(method, path, json=body, headers=as_(token or env.token))


async def approve(env: Env, post_id: Any, version: int = 1) -> httpx.Response:
    return await call(env, "POST", f"/v1/posts/{post_id}/approve", {"base_version": version})


async def reject(
    env: Env,
    post_id: Any,
    version: int = 1,
    reasons: list[str] | None = None,
    note: str | None = "Too salesy",
    **extra: Any,
) -> httpx.Response:
    body = {"base_version": version, "reasons": reasons or ["off_brand", "tone"], "note": note}
    return await call(env, "POST", f"/v1/posts/{post_id}/reject", {**body, **extra})


async def edit(
    env: Env, post_id: Any, *variants: dict[str, Any], version: int = 1, **top: Any
) -> httpx.Response:
    body = {"base_version": version, "variants": list(variants), **top}
    return await call(env, "PATCH", f"/v1/posts/{post_id}", body)


def ig(**fields: Any) -> dict[str, Any]:
    return {"platform": "instagram", **fields}


async def undo(env: Env, post_id: Any) -> httpx.Response:
    return await call(env, "POST", f"/v1/posts/{post_id}/undo")


async def retry(env: Env, post_id: Any) -> httpx.Response:
    return await call(env, "POST", f"/v1/posts/{post_id}/retry")


def code(r: httpx.Response) -> tuple[int, str]:
    return r.status_code, r.json()["error"]["code"]


def details(r: httpx.Response) -> dict[str, Any]:
    d: dict[str, Any] = r.json()["error"]["details"]
    return d


async def post_row(env: Env, post_id: uuid.UUID) -> dict[str, Any]:
    (row,) = await rows(env.c.engine, "SELECT * FROM posts WHERE id = :i", i=post_id)
    return row


async def variant(env: Env, post_id: uuid.UUID, platform: str = "instagram") -> dict[str, Any]:
    (row,) = await rows(
        env.c.engine,
        "SELECT * FROM post_variants WHERE post_id = :i AND platform = :p",
        i=post_id,
        p=platform,
    )
    return row


async def events(env: Env, post_id: uuid.UUID) -> list[dict[str, Any]]:
    return await rows(
        env.c.engine, "SELECT * FROM review_events WHERE post_id = :i ORDER BY id", i=post_id
    )


async def slot_time(env: Env, post_id: uuid.UUID) -> datetime:
    t: datetime = await scalar(
        env.c.engine,
        "SELECT s.starts_at FROM calendar_slots s JOIN posts p ON p.slot_id = s.id WHERE p.id = :i",
        i=post_id,
    )
    return t


async def job_total(env: Env) -> int:
    n: int = await scalar(env.c.engine, "SELECT count(*) FROM jobs")
    return n


async def state(env: Env, post_id: uuid.UUID) -> dict[str, Any]:
    """Everything a refused request must leave as it was."""
    (p,) = await rows(
        env.c.engine,
        "SELECT status, version, pending_job_id FROM posts WHERE id = :i",
        i=post_id,
    )
    vs = await rows(
        env.c.engine,
        "SELECT platform, text, hashtags, first_comment, alt_text, link, asset_id,"
        " visual_source, ai_generated, visual_reason, review_flags"
        " FROM post_variants WHERE post_id = :i ORDER BY platform",
        i=post_id,
    )
    return {
        "post": p,
        "variants": vs,
        "events": len(await events(env, post_id)),
        "starts_at": await slot_time(env, post_id),
        "jobs": await job_total(env),
    }


async def user_of(env: Env, token: str | None = None) -> uuid.UUID:
    security = importlib.import_module("app.core.security")
    found: uuid.UUID = await scalar(
        env.c.engine,
        "SELECT user_id FROM sessions WHERE token_hash = :h",
        h=security.hash_token(token or env.token),
    )
    return found


def handlers(rig: Rig, http: Any) -> dict[str, Any]:
    kw = {"registry": rig.registry, "storage": rig.storage, "client": http}
    return {
        name: partial(importlib.import_module(f"app.workers.handlers.{name}").run, **kw)
        for name in ("review_check", "post_regeneration")
    }


async def run_jobs(
    env: Env, rig: Rig, *job_ids: uuid.UUID, net: Net | None = None
) -> list[dict[str, Any]]:
    """Runs the given jobs (oldest first) and returns their rows."""
    # Only the jobs under test may be claimable (lessons, 013).
    queued = [j for j in job_ids if (await job_row(env.c.engine, j))["status"] == "queued"]
    assert queued == list(job_ids)
    await sql(env.c.engine, "UPDATE jobs SET status = 'succeeded' WHERE status = 'queued'")
    for j in job_ids:
        await sql(env.c.engine, "UPDATE jobs SET status = 'queued' WHERE id = :i", i=j)
    async with (net or Net()).client() as http:
        worker = make_worker(env.c.engine, handlers=handlers(rig, http))
        for _ in job_ids:
            assert await worker.run_once() is True
    out = [await job_row(env.c.engine, j) for j in job_ids]
    for row in out:
        assert row["status"] == "succeeded", row["error"]
    return out


def job_of(r: httpx.Response) -> uuid.UUID:
    assert r.status_code == 200, r.text
    return uuid.UUID(r.json()["job_id"])


async def pending(env: Env, post_id: uuid.UUID) -> uuid.UUID:
    found = (await post_row(env, post_id))["pending_job_id"]
    assert found is not None
    return uuid.UUID(str(found))


def pin(monkeypatch: pytest.MonkeyPatch, when: datetime) -> None:
    monkeypatch.setattr(review(), "now", lambda: when)


def delete_on_lock(monkeypatch: pytest.MonkeyPatch, env: Env, post_id: uuid.UUID) -> list[bool]:
    """Deletes the post just before the service's first `SELECT … FROM posts … FOR UPDATE`, as
    if it went between `authorize` and the lock."""
    from sqlalchemy.sql import Select
    from sqlalchemy.sql.util import find_tables

    fired: list[bool] = []

    def wrap(name: str) -> None:
        original = getattr(AsyncSession, name)

        async def wrapper(self: Any, statement: Any, *a: Any, **kw: Any) -> Any:
            if (
                not fired
                and isinstance(statement, Select)
                and statement._for_update_arg is not None
                and any(t.name == "posts" for t in find_tables(statement, include_joins=True))
            ):
                fired.append(True)
                await sql(env.c.engine, "DELETE FROM posts WHERE id = :i", i=post_id)
            return await original(self, statement, *a, **kw)

        monkeypatch.setattr(AsyncSession, name, wrapper)

    for name in ("execute", "scalar", "scalars"):
        wrap(name)
    return fired


class TestFR_G1:
    async def test_fr_g1_1_queue_lists_needs_review_in_time_order_with_flags(
        self, env: Env
    ) -> None:
        brand2 = await make_brand(env.c.engine, env.c.workspace_id, HOME)
        warn = flag("ai_media_label")
        a1 = await make_post(env, days=3, flags=[warn])
        a2 = await make_post(env, days=1)
        a3 = await make_post(env, days=1)  # same time as a2: the id breaks the tie
        b1 = await make_post(env, days=2, brand_id=brand2)
        await make_post(env, days=4, status="approved")
        await make_post(env, days=5, status="rejected", brand_id=brand2)
        times = {p: await slot_time(env, p) for p in (a1, a2, a3, b1)}
        want = sorted(times, key=lambda p: (times[p], p))
        assert {*want[:2]} == {a2, a3}

        r = await call(env, "GET", f"/v1/workspaces/{env.c.workspace_id}/review-queue")
        assert r.status_code == 200, r.text
        body = r.json()
        assert set(body) == {"items", "next_cursor", "waiting"}
        assert [i["id"] for i in body["items"]] == [str(p) for p in want]
        assert body["next_cursor"] is None
        waiting = sorted(
            [
                {"brand_id": str(env.brand_id), "count": 3, "timezone": "UTC"},
                {"brand_id": str(brand2), "count": 1, "timezone": "UTC"},
            ],
            key=lambda w: uuid.UUID(str(w["brand_id"])),
        )
        assert body["waiting"] == waiting
        first = next(i for i in body["items"] if i["id"] == str(a1))
        assert first["version"] == 1
        assert first["pending_job_id"] is None
        assert first["idea"] == "Tonkotsu, 18 hours in the pot"
        assert first["why_now"] == "First cold week"
        (v,) = first["variants"]
        assert [(f["level"], f["code"]) for f in v["review_flags"]] == [("warn", "ai_media_label")]

        r = await call(
            env,
            "GET",
            f"/v1/workspaces/{env.c.workspace_id}/review-queue?brand_id={brand2}",
        )
        assert r.status_code == 200, r.text
        assert [i["id"] for i in r.json()["items"]] == [str(b1)]
        assert r.json()["waiting"] == waiting

    async def test_fr_g1_1_waiting_carries_each_brands_timezone(self, env: Env) -> None:
        london = await make_brand(env.c.engine, env.c.workspace_id, HOME)
        await sql(
            env.c.engine, "UPDATE brands SET timezone = 'Europe/London' WHERE id = :i", i=london
        )
        await make_post(env, days=1)
        await make_post(env, days=2, brand_id=london)
        await make_post(env, days=3, brand_id=london)
        base = f"/v1/workspaces/{env.c.workspace_id}/review-queue"
        want = sorted(
            [
                {"brand_id": str(env.brand_id), "count": 1, "timezone": "UTC"},
                {"brand_id": str(london), "count": 2, "timezone": "Europe/London"},
            ],
            key=lambda w: uuid.UUID(str(w["brand_id"])),
        )
        for query in ("", f"?brand_id={london}", f"?brand_id={env.brand_id}"):
            r = await call(env, "GET", base + query)
            assert r.status_code == 200, r.text
            assert r.json()["waiting"] == want, query

    async def test_fr_g1_2_keyset_pages_survive_an_approval_and_refuse_foreign_cursors(
        self, env: Env
    ) -> None:
        # Creation (id) order differs from time order, and two share a time.
        a = await make_post(env, days=2)
        b = await make_post(env, days=1)
        c = await make_post(env, days=2)
        base = f"/v1/workspaces/{env.c.workspace_id}/review-queue"

        async def page(query: str) -> dict[str, Any]:
            r = await call(env, "GET", base + query)
            assert r.status_code == 200, r.text
            out: dict[str, Any] = r.json()
            return out

        seen = []
        cursor = ""
        for _ in range(3):
            got = await page(f"?limit=1&cursor={cursor}")
            assert len(got["items"]) == 1
            seen.append(got["items"][0]["id"])
            cursor = got["next_cursor"] or ""
        times = {p: await slot_time(env, p) for p in (a, b, c)}
        assert seen == [str(p) for p in sorted(times, key=lambda p: (times[p], p))]
        assert seen[0] == str(b)
        assert got["next_cursor"] is None

        first = await page("?limit=1")
        assert first["items"][0]["id"] == str(b)
        await sql(env.c.engine, "UPDATE posts SET status = 'approved' WHERE id = :i", i=b)
        second = await page(f"?limit=50&cursor={first['next_cursor']}")
        assert [i["id"] for i in second["items"]] == seen[1:]
        assert second["next_cursor"] is None

        async with other_workspace(env.c) as ws:
            foreign_brand = await make_brand(env.c.engine, ws, HOME)
            foreign = await make_post(env, workspace_id=ws, brand_id=foreign_brand)
            for bad in (uuid.uuid4(), foreign):
                r = await call(env, "GET", f"{base}?cursor={bad}")
                assert code(r) == (422, "invalid_cursor")
            r = await call(env, "GET", f"{base}?brand_id={foreign_brand}")
            assert r.status_code == 200, r.text
            assert r.json()["items"] == []
        for limit in (0, 101):
            r = await call(env, "GET", f"{base}?limit={limit}")
            assert r.status_code == 422

    async def test_fr_g1_3_approve_a_warn_only_post(self, env: Env, rig: Rig) -> None:
        post = await with_photo(env, rig, flags=[flag("ai_media_label"), flag("hashtag_count")])
        jobs = await job_total(env)
        r = await approve(env, post)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "approved"
        assert r.json()["version"] == 2
        row = await post_row(env, post)
        assert (row["status"], row["version"], row["pending_job_id"]) == ("approved", 2, None)
        (ev,) = await events(env, post)
        assert ev["kind"] == "approve"
        assert ev["actor_id"] == await user_of(env)
        assert ev["version"] == 2
        assert await job_total(env) == jobs

    async def test_fr_g1_4_approve_refuses_blocked_stale_and_reviewed_posts(
        self, env: Env, rig: Rig
    ) -> None:
        no_visual = await make_post(env, flags=[NO_VISUAL])
        gone = await with_photo(env, rig)
        await sql(
            env.c.engine,
            "UPDATE assets SET deleted_at = now() WHERE id = :i",
            i=(await variant(env, gone))["asset_id"],
        )
        unset = await make_post(env, source="uploaded")  # asset_id NULL, visual_source uploaded
        moderated = await with_photo(
            env, rig, flags=[flag("moderation_text", "block"), flag("tone")]
        )
        stale = await with_photo(env, rig)
        approved = await with_photo(env, rig, status="approved")
        rejected = await with_photo(env, rig, status="rejected")
        cases = [
            (no_visual, 1, "post_blocked", {"flags": ["block:no_visual"]}),
            (gone, 1, "post_blocked", {"flags": ["block:no_visual"]}),
            (unset, 1, "post_blocked", {"flags": ["block:no_visual"]}),
            (moderated, 1, "post_blocked", {"flags": ["block:moderation_text"]}),
            (stale, 2, "post_version_conflict", {"current_version": 1}),
            (approved, 1, "post_not_in_review", {"status": "approved"}),
            (rejected, 1, "post_not_in_review", {"status": "rejected"}),
        ]
        for post, version, want, want_details in cases:
            before = await state(env, post)
            r = await approve(env, post, version)
            assert code(r) == (409, want), (post, r.text)
            assert details(r) == want_details
            assert await state(env, post) == before

    async def test_fr_g1_19_undo_within_ten_minutes(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        approved = await with_photo(env, rig)
        assert (await approve(env, approved)).status_code == 200
        scheduled = await with_photo(env, rig)
        assert (await approve(env, scheduled)).status_code == 200
        await sql(env.c.engine, "UPDATE posts SET status = 'scheduled' WHERE id = :i", i=scheduled)
        rejected = await with_photo(env, rig)
        assert (await reject(env, rejected)).status_code == 200
        for post in (approved, scheduled, rejected):
            (last,) = await events(env, post)
            pin(monkeypatch, last["created_at"] + timedelta(minutes=10))
            r = await undo(env, post)
            assert r.status_code == 200, r.text
            assert set(r.json()) == {"post", "job_id"}
            assert r.json()["job_id"] is None
            assert r.json()["post"]["status"] == "needs_review"
            row = await post_row(env, post)
            assert (row["status"], row["version"], row["pending_job_id"]) == (
                "needs_review",
                3,
                None,
            )
            evs = await events(env, post)
            assert [e["kind"] for e in evs][-1] == "undo"
            assert evs[-1]["version"] == 3
            assert evs[-1]["actor_id"] == await user_of(env)

    async def test_fr_g1_19_undo_unavailable(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        late = await with_photo(env, rig)
        assert (await approve(env, late)).status_code == 200
        (ev,) = await events(env, late)
        cases: list[tuple[uuid.UUID, datetime, str]] = [
            (late, ev["created_at"] + timedelta(minutes=10, seconds=1), "approved")
        ]
        fresh = await with_photo(env, rig)
        cases.append((fresh, datetime.now(UTC), "needs_review"))
        for status in ("publishing", "published", "failed"):
            post = await with_photo(env, rig)
            assert (await approve(env, post)).status_code == 200
            await sql(env.c.engine, "UPDATE posts SET status = :s WHERE id = :i", s=status, i=post)
            (ev,) = await events(env, post)
            cases.append((post, ev["created_at"] + timedelta(minutes=1), status))
        undone = await with_photo(env, rig)
        assert (await approve(env, undone)).status_code == 200
        assert (await undo(env, undone)).status_code == 200
        await sql(env.c.engine, "UPDATE posts SET status = 'approved' WHERE id = :i", i=undone)
        cases.append((undone, datetime.now(UTC), "approved"))  # latest event is the undo
        no_event = await with_photo(env, rig, status="approved")
        cases.append((no_event, datetime.now(UTC), "approved"))
        for post, when, status in cases:
            pin(monkeypatch, when)
            before = await state(env, post)
            r = await undo(env, post)
            assert code(r) == (409, "undo_unavailable"), (status, r.text)
            assert details(r) == {"status": status}
            assert await state(env, post) == before

    async def test_fr_g1_19_undo_of_a_waiting_reject_queues_a_check(
        self, env: Env, rig: Rig
    ) -> None:
        post = await with_photo(env, rig)
        assert (await edit(env, post, ig(text="New words."))).status_code == 200
        assert (await reject(env, post, 2)).status_code == 200
        r = await undo(env, post)
        job_id = job_of(r)
        assert await pending(env, post) == job_id
        row = await job_row(env.c.engine, job_id)
        assert row["type"] == "review_check"
        assert row["max_attempts"] == 3
        assert row["payload"] == {"post_id": str(post), "version": 4}

    @pytest.mark.parametrize("route", ["approve", "reject", "edit", "undo", "retry"])
    async def test_fr_g1_21_post_deleted_after_authorize_is_404(
        self, route: str, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        post = await with_photo(env, rig)
        fired = delete_on_lock(monkeypatch, env, post)
        if route == "approve":
            r = await approve(env, post)
        elif route == "reject":
            r = await reject(env, post)
        elif route == "edit":
            r = await edit(env, post, ig(text="New words."))
        elif route == "undo":
            r = await undo(env, post)
        else:
            r = await retry(env, post)
        assert code(r) == (404, "post_not_found"), r.text
        assert fired == [True]


class TestFR_G2:
    async def test_fr_g2_7_edit_text_and_hashtags_records_a_diff_and_queues_a_check(
        self, env: Env, rig: Rig
    ) -> None:
        post = await with_photo(env, rig)
        r = await edit(env, post, ig(text="Fresh noodles today.", hashtags=["#ramen", "noodles"]))
        assert r.status_code == 200, r.text
        assert set(r.json()) == {"post", "job_id"}
        v = await variant(env, post)
        assert v["text"] == "Fresh noodles today."
        assert v["hashtags"] == ["ramen", "noodles"]
        assert [(f["level"], f["code"], f["message"]) for f in v["review_flags"]] == [
            ("block", RECHECK, RECHECK_MESSAGE)
        ]
        row = await post_row(env, post)
        assert row["version"] == 2
        assert r.json()["post"]["version"] == 2
        (ev,) = await events(env, post)
        assert ev["kind"] == "edit"
        assert ev["version"] == 2
        assert ev["actor_id"] == await user_of(env)
        assert ev["diff"] == [
            {"field": "text", "platform": "instagram", "from": OLD_TEXT, "to": v["text"]},
            {"field": "hashtags", "platform": "instagram", "from": OLD_TAGS, "to": v["hashtags"]},
        ]
        job_id = job_of(r)
        assert row["pending_job_id"] == job_id
        assert r.json()["post"]["pending_job_id"] == str(job_id)
        job = await job_row(env.c.engine, job_id)
        assert (job["type"], job["status"], job["max_attempts"]) == ("review_check", "queued", 3)
        assert job["payload"] == {"post_id": str(post), "version": 2}
        r = await approve(env, post, 2)  # the pending check holds approval
        assert code(r) == (409, "post_blocked")
        assert details(r) == {"flags": [f"block:{RECHECK}"]}

    async def test_fr_g2_7_diff_order_and_format(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        old_asset = await photo(env, rig, alt=OLD_ALT)
        post = await make_post(env, asset_id=old_asset, extra_platforms=("facebook",))
        new_asset = await photo(env, rig, alt="", colour="blue")
        old_time = await slot_time(env, post)
        pin(monkeypatch, datetime.now(UTC))
        new_time = old_time + timedelta(hours=1)
        r = await edit(
            env,
            post,
            {"platform": "facebook", "text": "Facebook words."},
            ig(
                asset_id=str(new_asset),
                alt_text="A new photo",
                first_comment="New comment",
                hashtags=["ramen"],
                text="Instagram words.",
            ),
            starts_at=new_time.astimezone(timezone(timedelta(hours=-5))).isoformat(),
        )
        assert r.status_code == 200, r.text
        (ev,) = await events(env, post)
        assert ev["diff"] == [
            {
                "field": "starts_at",
                "platform": None,
                "from": old_time.astimezone(UTC).isoformat(),
                "to": new_time.astimezone(UTC).isoformat(),
            },
            {"field": "text", "platform": "facebook", "from": OLD_TEXT, "to": "Facebook words."},
            {"field": "text", "platform": "instagram", "from": OLD_TEXT, "to": "Instagram words."},
            {"field": "hashtags", "platform": "instagram", "from": OLD_TAGS, "to": ["ramen"]},
            {
                "field": "first_comment",
                "platform": "instagram",
                "from": OLD_COMMENT,
                "to": "New comment",
            },
            {"field": "alt_text", "platform": "instagram", "from": OLD_ALT, "to": "A new photo"},
            {
                "field": "asset_id",
                "platform": "instagram",
                "from": str(old_asset),
                "to": str(new_asset),
            },
        ]
        assert ev["diff"][0]["to"].endswith("+00:00")
        for p in ("facebook", "instagram"):
            assert flag_keys(await variant(env, post, p)) == [f"block:{RECHECK}"]

    async def test_fr_g2_8_edit_refuses_stale_reviewed_missing_and_unknown(
        self, env: Env, rig: Rig
    ) -> None:
        post = await with_photo(env, rig)
        approved = await with_photo(env, rig, status="approved")
        before = await state(env, post)
        r = await edit(env, post, ig(text="New words."), version=2)
        assert code(r) == (409, "post_version_conflict")
        assert details(r) == {"current_version": 1}
        assert await state(env, post) == before
        r = await edit(env, approved, ig(text="New words."))
        assert code(r) == (409, "post_not_in_review")
        assert details(r) == {"status": "approved"}
        r = await edit(env, post, {"platform": "facebook", "text": "New words."})
        assert code(r) == (422, "variant_not_found")
        r = await edit(env, post, ig(text="New words.", link="https://example.com/x"))
        assert code(r) == (422, "validation_error")
        r = await edit(env, post, ig(text="New words."), link="https://example.com/x")
        assert code(r) == (422, "validation_error")
        r = await edit(env, post, ig(text="One."), ig(text="Two."))  # repeated platform
        assert code(r) == (422, "validation_error")
        assert await state(env, post) == before

    @pytest.mark.parametrize(
        ("change", "want"),
        [
            ({"text": "x" * 2193, "hashtags": ["#ramen"]}, "caption_too_long"),
            ({"hashtags": [f"tag{i}" for i in range(6)]}, "too_many_hashtags"),
            ({"hashtags": ["Ramen", "ramen"]}, "validation_error"),
            ({"hashtags": ["ramen", "ra​men"]}, "validation_error"),
            ({"hashtags": ["ra​men"]}, "validation_error"),
            ({"hashtags": ["ｒａｍｅｎ", "ramen"]}, "validation_error"),
            ({"hashtags": ["two words"]}, "validation_error"),
            ({"hashtags": ["##ramen"]}, "validation_error"),
            ({"text": "   "}, "validation_error"),
            ({"text": "bad\x00text"}, "validation_error"),
            ({"first_comment": "bad\x00text"}, "validation_error"),
            ({"first_comment": "f" * 501}, "validation_error"),
            ({"alt_text": "a" * 251}, "validation_error"),
            ({"alt_text": "   "}, "validation_error"),
            ({"alt_text": "one\ntwo"}, "validation_error"),
            # Hardening: refused by the model, before the platform rules would answer.
            ({"hashtags": [f"t{i}" for i in range(31)]}, "validation_error"),
            ({"text": "x" * 63207}, "validation_error"),
            ({"first_comment": "   "}, "validation_error"),
        ],
    )
    async def test_fr_g2_9_instagram_limits_and_input_rules(
        self, change: dict[str, Any], want: str, env: Env, rig: Rig
    ) -> None:
        post = await with_photo(env, rig)
        before = await state(env, post)
        r = await edit(env, post, ig(**change))
        assert code(r) == (422, want), r.text
        if want == "caption_too_long":
            assert details(r) == {"limit": 2200, "length": 2201}
        assert await state(env, post) == before

    async def test_fr_h8_a_linkedin_edit_leaves_room_for_the_link_sent_in_its_text(
        self, env: Env
    ) -> None:
        post = await make_post(env, platform="linkedin")  # it links to the home page
        change: dict[str, Any] = {"platform": "linkedin", "text": "x" * 3000, "hashtags": []}
        r = await edit(env, post, change)
        assert code(r) == (422, "caption_too_long"), r.text
        length = details(r)["length"]
        change["text"] = "x" * (3000 - (length - 3000))
        assert (await edit(env, post, change)).status_code == 200

    async def test_fr_g2_9_caption_at_the_limit_and_accepted_forms(
        self, env: Env, rig: Rig
    ) -> None:
        post = await with_photo(env, rig)
        r = await edit(env, post, ig(text="x" * 2192, hashtags=["#ramen"]))
        assert r.status_code == 200, r.text
        v = await variant(env, post)
        assert len(pg().compose("instagram", v["text"], v["hashtags"])) == 2200
        r = await edit(env, post, ig(text="Short.", hashtags=["＃ramen", "noodles"]), version=2)
        assert r.status_code == 200, r.text
        assert (await variant(env, post))["hashtags"] == ["ramen", "noodles"]
        r = await edit(env, post, ig(first_comment=""), version=3)
        assert r.status_code == 200, r.text
        assert (await variant(env, post))["first_comment"] is None
        r = await edit(
            env, post, ig(text="Short.", hashtags=[f"t{i}" for i in range(5)]), version=4
        )
        assert r.status_code == 200, r.text
        r = await edit(env, post, ig(first_comment="Line one\nline two\ttab"), version=5)
        assert r.status_code == 200, r.text

    async def test_fr_g2_9_gbp_hashtags_and_facebook_first_comment(
        self, env: Env, rig: Rig
    ) -> None:
        gbp = await with_photo(env, rig, platform="gbp")
        facebook = await with_photo(env, rig, platform="facebook")
        before = await state(env, gbp)
        r = await edit(env, gbp, {"platform": "gbp", "hashtags": ["ramen"]})
        assert code(r) == (422, "too_many_hashtags")
        assert await state(env, gbp) == before
        before = await state(env, facebook)
        r = await edit(env, facebook, {"platform": "facebook", "first_comment": "Hello"})
        assert code(r) == (422, "first_comment_not_supported")
        assert await state(env, facebook) == before

    async def test_fr_g2_10_swap_to_an_uploaded_asset(self, env: Env, rig: Rig) -> None:
        post = await with_photo(env, rig)
        old = (await variant(env, post))["asset_id"]
        new = await photo(env, rig, alt="", colour="blue")
        r = await edit(env, post, ig(asset_id=str(new), alt_text="A new photo of ramen"))
        assert r.status_code == 200, r.text
        v = await variant(env, post)
        assert v["asset_id"] == new
        assert (v["visual_source"], v["ai_generated"]) == ("uploaded", False)
        assert v["visual_reason"] == "Chosen by a reviewer."
        assert v["alt_text"] == "A new photo of ramen"
        assert flag_keys(v) == [f"block:{RECHECK}"]
        (ev,) = await events(env, post)
        assert sorted(ev["diff"], key=lambda d: d["field"]) == [
            {"field": "alt_text", "platform": "instagram", "from": OLD_ALT, "to": v["alt_text"]},
            {"field": "asset_id", "platform": "instagram", "from": str(old), "to": str(new)},
        ]

    async def test_fr_g2_10_swap_keeps_or_copies_the_alt_text(self, env: Env, rig: Rig) -> None:
        same = await with_photo(env, rig)
        same_asset = await photo(env, rig, alt=OLD_ALT, colour="blue")
        r = await edit(env, same, ig(asset_id=str(same_asset)))
        assert r.status_code == 200, r.text
        (ev,) = await events(env, same)
        assert [d["field"] for d in ev["diff"]] == ["asset_id"]
        copied = await with_photo(env, rig)
        copy_asset = await photo(env, rig, alt="Ramen close-up", colour="green")
        r = await edit(env, copied, ig(asset_id=str(copy_asset)))
        assert r.status_code == 200, r.text
        assert (await variant(env, copied))["alt_text"] == "Ramen close-up"
        (ev,) = await events(env, copied)
        assert sorted(d["field"] for d in ev["diff"]) == ["alt_text", "asset_id"]
        alt = next(d for d in ev["diff"] if d["field"] == "alt_text")
        assert (alt["from"], alt["to"]) == (OLD_ALT, "Ramen close-up")

    async def test_fr_g2_10_generated_asset_sets_ai_generated(self, env: Env, rig: Rig) -> None:
        post = await with_photo(env, rig)
        generated = await photo(env, rig, source="generated", alt="An AI bowl")
        r = await edit(env, post, ig(asset_id=str(generated)))
        assert r.status_code == 200, r.text
        v = await variant(env, post)
        assert (v["asset_id"], v["visual_source"], v["ai_generated"]) == (
            generated,
            "generated",
            True,
        )

    async def test_fr_g2_10_unusable_assets_are_one_422(self, env: Env, rig: Rig) -> None:
        post = await with_photo(env, rig)
        original = (await variant(env, post))["asset_id"]
        brand2 = await make_brand(env.c.engine, env.c.workspace_id, HOME)
        bad: list[Any] = [
            await raw_asset(env, env.c.workspace_id, brand2),
            uuid.uuid4(),
        ]
        deleted, _ = await add_asset(env, rig, "blue", deleted=True)
        derived, _ = await add_asset(env, rig, "blue", parent_id=original)
        logo, _ = await add_asset(env, rig, "blue", type="logo")
        bad += [deleted, derived, logo]
        await sql(env.c.engine, "UPDATE assets SET alt_text = 'Fine alt'")
        before = await state(env, post)
        async with other_workspace(env.c) as ws:
            bad.append(await raw_asset(env, ws, await make_brand(env.c.engine, ws, HOME)))
            for asset_id in bad:
                r = await edit(env, post, ig(asset_id=str(asset_id), alt_text="A photo"))
                assert code(r) == (422, "asset_not_usable"), asset_id
        generated = await photo(env, rig, source="generated", alt="An AI bowl")
        await sql(
            env.c.engine,
            "UPDATE workspaces SET ai_images = 'never' WHERE id = :i",
            i=env.c.workspace_id,
        )
        before["jobs"] = await job_total(env)
        r = await edit(env, post, ig(asset_id=str(generated), alt_text="A photo"))
        assert code(r) == (422, "asset_not_usable")
        assert await state(env, post) == before

    async def test_fr_g2_10_missing_or_bad_asset_alt_text_needs_one(
        self, env: Env, rig: Rig
    ) -> None:
        post = await with_photo(env, rig)
        before = await state(env, post)
        for alt in ("", "a" * 251):
            asset_id = await photo(env, rig, alt=alt, colour="blue")
            r = await edit(env, post, ig(asset_id=str(asset_id)))
            assert code(r) == (422, "alt_text_required"), alt
        assert await state(env, post) == before

    async def test_fr_g2_11_moving_the_post_one_hour(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        real = datetime.now(UTC).replace(microsecond=0)
        pinned = real + timedelta(days=30)
        pin(monkeypatch, pinned)
        post = await with_photo(env, rig, days=40)
        old = await slot_time(env, post)
        new = pinned + timedelta(hours=1)
        r = await edit(
            env, post, starts_at=new.astimezone(timezone(timedelta(hours=2))).isoformat()
        )
        assert r.status_code == 200, r.text
        assert r.json()["job_id"] is None
        assert datetime.fromisoformat(r.json()["post"]["starts_at"]) == new
        assert await slot_time(env, post) == new
        row = await post_row(env, post)
        assert (row["version"], row["pending_job_id"]) == (2, None)
        assert (await variant(env, post))["review_flags"] == []
        (ev,) = await events(env, post)
        assert ev["diff"] == [
            {
                "field": "starts_at",
                "platform": None,
                "from": old.astimezone(UTC).isoformat(),
                "to": new.astimezone(UTC).isoformat(),
            }
        ]
        assert ev["diff"][0]["to"].endswith("+00:00")

    async def test_fr_g2_11_bad_schedule_times(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        real = datetime.now(UTC).replace(microsecond=0)
        pinned = real + timedelta(days=30)
        pin(monkeypatch, pinned)
        post = await with_photo(env, rig, days=40)
        before = await state(env, post)
        for value in (
            pinned.isoformat(),
            (pinned - timedelta(minutes=1)).isoformat(),
            (real + timedelta(days=2)).isoformat(),  # future by the real clock only
            (pinned + timedelta(days=367)).isoformat(),
            "0001-01-01T00:00:00+05:00",
            "9999-12-31T23:59:59-05:00",
        ):
            r = await edit(env, post, starts_at=value)
            assert code(r) == (422, "invalid_schedule_time"), (value, r.text)
        naive = (pinned + timedelta(hours=1)).replace(tzinfo=None).isoformat()
        r = await edit(env, post, starts_at=naive)
        assert code(r) == (422, "validation_error")
        assert await state(env, post) == before
        far = pinned + timedelta(days=366)
        r = await edit(env, post, starts_at=far.isoformat())
        assert r.status_code == 200, r.text
        assert await slot_time(env, post) == far

    async def test_fr_g2_11_unchanged_past_time_is_not_validated(self, env: Env, rig: Rig) -> None:
        post = await with_photo(env, rig, days=-1)
        old = await slot_time(env, post)
        same = old.astimezone(timezone(timedelta(hours=5, minutes=30))).isoformat()
        r = await edit(env, post, ig(text="New words."), starts_at=same)
        assert r.status_code == 200, r.text
        (ev,) = await events(env, post)
        assert [d["field"] for d in ev["diff"]] == ["text"]
        assert await slot_time(env, post) == old

    async def test_fr_g2_12_an_edit_without_changes_writes_nothing(
        self, env: Env, rig: Rig
    ) -> None:
        post = await with_photo(env, rig)
        v = await variant(env, post)
        before = await state(env, post)
        same = (await slot_time(env, post)).astimezone(timezone(timedelta(hours=-3)))
        r = await edit(
            env,
            post,
            ig(
                text=OLD_TEXT,
                hashtags=["#" + t for t in OLD_TAGS],
                first_comment=OLD_COMMENT,
                alt_text=OLD_ALT,
                asset_id=str(v["asset_id"]),
            ),
            starts_at=same.isoformat(),
        )
        assert r.status_code == 200, r.text
        assert r.json()["job_id"] is None
        assert r.json()["post"]["version"] == 1
        assert await state(env, post) == before
        r = await edit(env, post)
        assert r.status_code == 200, r.text
        assert r.json()["job_id"] is None
        assert await state(env, post) == before

    async def test_fr_g2_13_review_check_flags_a_health_cure_claim(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env, industry={"vertical": "health", "speciality": "Herbal clinic"})
        post = await with_photo(env, rig)
        r = await edit(env, post, ig(text="This tea will cure your cold."))
        job_id = job_of(r)
        (row,) = await run_jobs(env, rig, job_id)
        assert row["result"] == {"outcome": "checked", "post_id": str(post)}
        keys = flag_keys(await variant(env, post))
        assert "block:health_cure_claim" in keys
        assert f"block:{RECHECK}" not in keys
        assert (await post_row(env, post))["pending_job_id"] is None

    async def test_fr_g2_13_clean_recheck_can_then_be_approved(self, env: Env, rig: Rig) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        data = await rig.storage.get(
            importlib.import_module("app.providers.storage.keys").asset_key(
                env.c.workspace_id, env.brand_id, (await variant(env, post))["asset_id"], "png"
            )
        )
        job_id = job_of(await edit(env, post, ig(text="Fresh noodles at lunch today.")))
        (row,) = await run_jobs(env, rig, job_id)
        assert row["result"] == {"outcome": "checked", "post_id": str(post)}
        assert not any(k.startswith("block:") for k in flag_keys(await variant(env, post)))
        assert any(c["image"] == data for c in rig.mod.calls)
        assert (await post_row(env, post))["pending_job_id"] is None
        r = await approve(env, post, 2)
        assert r.status_code == 200, r.text

    async def test_fr_g2_14_stale_version_skips_without_provider_calls(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        job_id = job_of(await edit(env, post, ig(text="New words.")))
        await sql(env.c.engine, "UPDATE posts SET version = 3 WHERE id = :i", i=post)
        before = await state(env, post)
        (row,) = await run_jobs(env, rig, job_id)
        assert row["result"] == {"outcome": "skipped"}
        assert rig.calls() == (0, 0, 0)
        assert await state(env, post) == before

    async def test_fr_g2_14_edit_during_the_gate_run_wins(self, env: Env, rig: Rig) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        first = job_of(await edit(env, post, ig(text="First words.")))
        second: list[uuid.UUID] = []
        complete_json = rig.text.complete_json

        async def edit_then_complete(**kw: Any) -> Any:
            if not second:
                async with asyncio.timeout(10):
                    second.append(job_of(await edit(env, post, ig(text="Second."), version=2)))
            return await complete_json(**kw)

        rig.text.complete_json = edit_then_complete
        (row,) = await run_jobs(env, rig, first)
        assert row["result"] == {"outcome": "skipped"}
        v = await variant(env, post)
        assert v["text"] == "Second."
        assert flag_keys(v) == [f"block:{RECHECK}"]
        assert await pending(env, post) == second[0]
        rig.text.complete_json = complete_json
        (row,) = await run_jobs(env, rig, second[0])
        assert row["result"] == {"outcome": "checked", "post_id": str(post)}

    async def test_fr_g2_14_time_edit_on_a_waiting_post_queues_the_next_check(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        first = job_of(await edit(env, post, ig(text="New words.")))
        later = (await slot_time(env, post)) + timedelta(hours=2)
        r = await edit(env, post, starts_at=later.isoformat(), version=2)
        second = job_of(r)
        assert second != first
        assert await pending(env, post) == second
        assert (await job_row(env.c.engine, second))["payload"] == {
            "post_id": str(post),
            "version": 3,
        }
        assert flag_keys(await variant(env, post)) == [f"block:{RECHECK}"]
        a, b = await run_jobs(env, rig, first, second)
        assert a["result"] == {"outcome": "skipped"}
        assert b["result"] == {"outcome": "checked", "post_id": str(post)}
        assert f"block:{RECHECK}" not in flag_keys(await variant(env, post))

    async def test_fr_g2_14_reject_after_an_edit_makes_the_check_skip(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        check = job_of(await edit(env, post, ig(text="New words.")))
        assert (await reject(env, post, 2)).status_code == 200
        before = await state(env, post)
        (row,) = await run_jobs(env, rig, check)
        assert row["result"] == {"outcome": "skipped"}
        assert (
            await scalar(
                env.c.engine, "SELECT count(*) FROM usage_records WHERE job_id = :i", i=check
            )
            == 0
        )
        assert await state(env, post) == before

    @pytest.mark.parametrize("end", ["cancelled", "dead", "cancel_requested"])
    async def test_fr_g2_15_retry_recovers_a_check_that_did_not_deliver(
        self, end: str, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        lost = job_of(await edit(env, post, ig(text="New words.")))
        if end == "cancel_requested":
            await sql(
                env.c.engine,
                "UPDATE jobs SET status = 'running', cancel_requested = true,"
                " locked_until = now() + interval '1 hour' WHERE id = :i",
                i=lost,
            )
        else:
            await sql(env.c.engine, "UPDATE jobs SET status = :s WHERE id = :i", s=end, i=lost)
        r = await retry(env, post)
        assert set(r.json()) == {"post", "job_id"}
        new = job_of(r)
        assert new != lost
        assert await pending(env, post) == new
        job = await job_row(env.c.engine, new)
        assert (job["type"], job["max_attempts"]) == ("review_check", 3)
        assert job["payload"] == {"post_id": str(post), "version": 2}
        assert (await post_row(env, post))["version"] == 2
        assert len(await events(env, post)) == 1
        assert job_of(await retry(env, post)) == new
        (row,) = await run_jobs(env, rig, new)
        assert row["result"] == {"outcome": "checked", "post_id": str(post)}
        assert f"block:{RECHECK}" not in flag_keys(await variant(env, post))

    async def test_fr_g2_15_retry_recovers_a_check_moderation_could_not_run(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        first = job_of(await edit(env, post, ig(text="Fresh noodles at lunch today.")))
        working = rig.mod.result
        rig.mod.result = importlib.import_module("app.providers.text.base").ProviderError(
            "moderation_down", retryable=True
        )
        (row,) = await run_jobs(env, rig, first)
        assert row["result"] == {"outcome": "checked", "post_id": str(post)}
        assert "block:moderation_failed" in flag_keys(await variant(env, post))
        assert (await post_row(env, post))["pending_job_id"] is None
        assert code(await approve(env, post, 2)) == (409, "post_blocked")

        new = job_of(await retry(env, post))
        assert new != first
        assert await pending(env, post) == new
        job = await job_row(env.c.engine, new)
        assert (job["type"], job["max_attempts"]) == ("review_check", 3)
        assert job["payload"] == {"post_id": str(post), "version": 2}
        assert flag_keys(await variant(env, post)) == [f"block:{RECHECK}"]
        assert (await post_row(env, post))["version"] == 2
        assert len(await events(env, post)) == 1
        assert job_of(await retry(env, post)) == new

        rig.mod.result = working
        (row,) = await run_jobs(env, rig, new)
        assert row["result"] == {"outcome": "checked", "post_id": str(post)}
        assert not any(k.startswith("block:") for k in flag_keys(await variant(env, post)))
        assert (await approve(env, post, 2)).status_code == 200

    async def test_fr_g2_15_nothing_to_retry(self, env: Env, rig: Rig) -> None:
        clean = await with_photo(env, rig)
        approved = await with_photo(env, rig, status="approved")
        for post in (clean, approved):
            before = await state(env, post)
            assert code(await retry(env, post)) == (409, "nothing_to_retry")
            assert await state(env, post) == before

    async def test_fr_g2_16_recheck_builds_the_same_gate_input_with_the_stored_link(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        seen: list[dict[str, Any]] = []
        gate = gate_mod()
        check = gate.check

        async def spy(*a: Any, **kw: Any) -> Any:
            seen.append(kw)
            return await check(*a, **kw)

        monkeypatch.setattr(gate, "check", spy)
        await go(env, rig, await add_slot(env, "facebook"), net=Net())
        (post,) = await rows(
            env.c.engine, "SELECT * FROM posts WHERE workspace_id = :w", w=env.c.workspace_id
        )
        post_id = post["id"]
        assert (await variant(env, post_id, "facebook"))["link"] == HOME
        await sql(
            env.c.engine,
            "UPDATE brands SET website_url = 'https://b.example.com/' WHERE id = :i",
            i=env.brand_id,
        )
        await sql(
            env.c.engine,
            "UPDATE post_variants SET review_flags = CAST(:f AS jsonb) WHERE post_id = :i",
            f=json.dumps([flag(RECHECK, "block", RECHECK_MESSAGE)]),
            i=post_id,
        )
        job_id = await add_job(
            env.c.engine,
            env.c.workspace_id,
            "review_check",
            {"post_id": str(post_id), "version": post["version"]},
            max_attempts=3,
        )
        (row,) = await run_jobs(env, rig, job_id)
        assert row["result"] == {"outcome": "checked", "post_id": str(post_id)}
        generated, rechecked = seen
        for key in ("text", "hashtags", "link", "images", "platform", "profile"):
            assert rechecked[key] == generated[key], key
        assert rechecked["link"] == HOME
        assert generated["images"] and generated["images"][0].ai_generated is True

    async def test_fr_g2_16_recheck_without_an_asset_adds_no_visual(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post = await make_post(env, flags=[flag(RECHECK, "block", RECHECK_MESSAGE)])
        job_id = await add_job(
            env.c.engine,
            env.c.workspace_id,
            "review_check",
            {"post_id": str(post), "version": 1},
            max_attempts=3,
        )
        (row,) = await run_jobs(env, rig, job_id)
        assert row["result"] == {"outcome": "checked", "post_id": str(post)}
        keys = flag_keys(await variant(env, post))
        assert "block:no_visual" in keys
        assert f"block:{RECHECK}" not in keys


class TestFR_G3:
    async def test_fr_g3_5_reject_records_reasons_and_queues_a_regeneration(
        self, env: Env, rig: Rig
    ) -> None:
        post = await with_photo(env, rig)
        r = await reject(env, post)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "rejected"
        assert r.json()["version"] == 2
        row = await post_row(env, post)
        assert (row["status"], row["version"]) == ("rejected", 2)
        (ev,) = await events(env, post)
        assert ev["kind"] == "reject"
        assert ev["reasons"] == ["off_brand", "tone"]
        assert ev["note"] == "Too salesy"
        assert ev["version"] == 2
        assert ev["actor_id"] == await user_of(env)
        job = await job_row(env.c.engine, await pending(env, post))
        assert (job["type"], job["status"], job["max_attempts"]) == (
            "post_regeneration",
            "queued",
            1,
        )
        assert job["payload"] == {"post_id": str(post), "version": 2}
        assert r.json()["pending_job_id"] == str(job["id"])

        blocked = await make_post(env, flags=[NO_VISUAL, flag("moderation_text", "block")])
        r = await reject(env, blocked, reasons=["bad_image"], note="   ")
        assert r.status_code == 200, r.text
        (ev,) = await events(env, blocked)
        assert ev["note"] is None
        assert ev["reasons"] == ["bad_image"]

    @pytest.mark.parametrize(
        "body",
        [
            {"reasons": []},
            {"reasons": ["boring"]},
            {"reasons": ["tone", "tone"]},
            {"reasons": ["other"], "note": None},
            {"reasons": ["other"], "note": "   "},
            {"reasons": ["tone"], "note": "n" * 1001},
            {"reasons": ["tone"], "note": "bad\x00note"},
            {"reasons": ["tone"], "colour": "red"},
            {"reasons": ["tone"], "base_version": 0},
        ],
    )
    async def test_fr_g3_6_reject_input_rules(
        self, body: dict[str, Any], env: Env, rig: Rig
    ) -> None:
        post = await with_photo(env, rig)
        before = await state(env, post)
        r = await call(
            env,
            "POST",
            f"/v1/posts/{post}/reject",
            {"base_version": 1, "note": None, **body},
        )
        assert code(r) == (422, "validation_error"), r.text
        assert await state(env, post) == before

    async def test_fr_g3_6_long_multiline_note_and_reviewed_post(self, env: Env, rig: Rig) -> None:
        post = await with_photo(env, rig)
        note = "line one\n" + "n" * 991
        assert len(note) == 1000
        r = await reject(env, post, reasons=["other"], note=note)
        assert r.status_code == 200, r.text
        (ev,) = await events(env, post)
        assert ev["note"] == note
        approved = await with_photo(env, rig, status="approved")
        before = await state(env, approved)
        r = await reject(env, approved)
        assert code(r) == (409, "post_not_in_review")
        assert details(r) == {"status": "approved"}
        assert await state(env, approved) == before
        stale = await with_photo(env, rig)
        r = await reject(env, stale, 3)
        assert code(r) == (409, "post_version_conflict")
        assert details(r) == {"current_version": 1}

    async def test_fr_g6_a_new_post_and_its_rewrite_each_tell_the_webhook(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        await add_hook(env.c, ["post.needs_review"])
        slot = await add_slot(env)
        await go(env, rig, slot)
        post = await scalar(env.c.engine, "SELECT id FROM posts WHERE slot_id = :s", s=slot)
        await run_jobs(env, rig, job_of_post(await reject(env, post)))
        assert await announced(env.c) == [("post.needs_review", "needs_review")] * 2

    async def test_fr_g3_17_regeneration_rewrites_the_post_with_the_feedback(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig, flags=[flag("stale_flag")])
        before = await variant(env, post)
        regen = job_of_post(await reject(env, post))
        (row,) = await run_jobs(env, rig, regen)
        assert row["result"] == {"outcome": "regenerated", "post_id": str(post)}
        (call_,) = [c for c in rig.text.calls if c["output"] == "PostCopy"]
        data = json.loads(call_["prompt"].removeprefix(pg().POST_PROMPT_HEADER))
        assert data["rejected"] == {"reasons": ["off_brand", "tone"], "note": "Too salesy"}
        assert call_["system"] == pg().POST_SYSTEM
        assert (
            await scalar(
                env.c.engine,
                "SELECT count(*) FROM posts WHERE slot_id = :s",
                s=(await post_row(env, post))["slot_id"],
            )
            == 1
        )
        p = await post_row(env, post)
        assert (p["status"], p["version"], p["pending_job_id"]) == ("needs_review", 3, None)
        (v,) = await rows(env.c.engine, "SELECT * FROM post_variants WHERE post_id = :i", i=post)
        copy = canned_copy()
        assert v["id"] == before["id"]
        assert v["text"] == f"{copy['hook']}\n\n{copy['body']}\n\n{copy['cta']}"
        assert v["alt_text"] == OLD_ALT  # the photo's own (FR-C3)
        assert v["first_comment"] == copy["first_comment"]
        assert v["hashtags"][:2] == ["norikitchen", "handrolls"]
        assert "warn:stale_flag" not in flag_keys(v)
        assert f"block:{RECHECK}" not in flag_keys(v)
        assert any(c["output"] == "ClaimCheck" for c in rig.text.calls)
        assert rig.mod.calls
        evs = await events(env, post)
        assert [e["kind"] for e in evs] == ["reject", "regenerated"]
        assert evs[1]["actor_id"] is None
        assert evs[1]["version"] == 3
        assert evs[0]["reasons"] == ["off_brand", "tone"]

    async def test_fr_g3_17_bad_image_picks_the_other_photo(self, env: Env, rig: Rig) -> None:
        await ready(env)
        owner = await photo(env, rig, source="owner", alt=OLD_ALT)  # the top tier
        other = await photo(env, rig, source="uploaded", alt="Other", colour="blue")
        post = await make_post(env, asset_id=owner, source="owner")
        regen = job_of_post(await reject(env, post, reasons=["bad_image"], note=None))
        (row,) = await run_jobs(env, rig, regen)
        assert row["result"] == {"outcome": "regenerated", "post_id": str(post)}
        v = await variant(env, post)
        base = await scalar(  # a composite of the photo (FR-E4) counts as the photo
            env.c.engine,
            "SELECT coalesce(parent_id, id) FROM assets WHERE id = :i",
            i=v["asset_id"],
        )
        assert base == other
        assert v["visual_source"] == "uploaded"

    async def test_fr_g3_18_undo_before_the_worker_makes_it_skip(self, env: Env, rig: Rig) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        regen = job_of_post(await reject(env, post))
        assert (await undo(env, post)).status_code == 200
        before = await state(env, post)
        (row,) = await run_jobs(env, rig, regen)
        assert row["result"] == {"outcome": "skipped"}
        assert rig.calls() == (0, 0, 0)
        assert await state(env, post) == before

    async def test_fr_g3_18_reject_undo_reject_runs_only_the_second_job(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        first = job_of_post(await reject(env, post))
        assert (await undo(env, post)).status_code == 200
        second = job_of_post(await reject(env, post, 3, reasons=["wrong_facts"], note=None))
        assert first != second
        a, b = await run_jobs(env, rig, first, second)
        assert a["result"] == {"outcome": "skipped"}
        assert b["result"] == {"outcome": "regenerated", "post_id": str(post)}
        p = await post_row(env, post)
        assert (p["status"], p["version"]) == ("needs_review", 5)

    async def test_fr_g3_18_undo_during_the_provider_call_writes_nothing(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        regen = job_of_post(await reject(env, post))
        undone: list[int] = []
        complete_json = rig.text.complete_json

        async def undo_then_complete(**kw: Any) -> Any:
            if not undone:
                async with asyncio.timeout(10):
                    undone.append((await undo(env, post)).status_code)
            return await complete_json(**kw)

        rig.text.complete_json = undo_then_complete
        (row,) = await run_jobs(env, rig, regen)
        assert undone == [200]
        assert row["result"] == {"outcome": "skipped"}
        p = await post_row(env, post)
        assert (p["status"], p["version"]) == ("needs_review", 3)
        v = await variant(env, post)
        assert v["text"] == OLD_TEXT
        assert [e["kind"] for e in await events(env, post)] == ["reject", "undo"]

    async def test_fr_g3_18_retry_recovers_a_failed_regeneration(self, env: Env, rig: Rig) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        lost = job_of_post(await reject(env, post))
        await sql(env.c.engine, "UPDATE jobs SET status = 'dead' WHERE id = :i", i=lost)
        new = job_of(await retry(env, post))
        assert new != lost
        assert await pending(env, post) == new
        job = await job_row(env.c.engine, new)
        assert (job["type"], job["max_attempts"]) == ("post_regeneration", 1)
        assert job["payload"] == {"post_id": str(post), "version": 2}
        assert job_of(await retry(env, post)) == new
        (row,) = await run_jobs(env, rig, new)
        assert row["result"] == {"outcome": "regenerated", "post_id": str(post)}


async def rejected(env: Env, rig: Rig, end: str = "dead") -> tuple[uuid.UUID, uuid.UUID]:
    """A rejected post whose rewrite job has the status `end` ("purged": the row is gone)."""
    await ready(env)
    post = await with_photo(env, rig)
    lost = job_of_post(await reject(env, post))
    if end == "purged":
        await sql(env.c.engine, "DELETE FROM jobs WHERE id = :i", i=lost)
    else:
        await sql(env.c.engine, "UPDATE jobs SET status = :s WHERE id = :i", s=end, i=lost)
    return post, lost


async def rewrites(env: Env, post_id: uuid.UUID) -> list[dict[str, Any]]:
    return await rows(
        env.c.engine,
        "SELECT * FROM jobs WHERE type = 'post_regeneration' AND payload->>'post_id' = :p"
        " ORDER BY id",
        p=str(post_id),
    )


class TestFR_G3_Recover:
    """Job 060: the tick's sixth step queues a rewrite that did not deliver again."""

    async def test_fr_g3_a_dead_rewrite_is_queued_again_once_a_day_and_delivers(
        self, env: Env, rig: Rig
    ) -> None:
        post, lost = await rejected(env, rig)
        scheduler = importlib.import_module("app.workers.scheduler")
        assert (await scheduler.tick(env.c.engine, publishers={}))["recovered"] == 1
        new = await pending(env, post)
        assert new != lost
        job = await job_row(env.c.engine, new)
        assert (job["type"], job["status"], job["max_attempts"]) == (
            "post_regeneration",
            "queued",
            1,
        )
        assert job["payload"] == {"post_id": str(post), "version": 2}
        day = await scalar(env.c.engine, "SELECT to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD')")
        assert job["dedupe_key"] == f"post_regeneration:{post}:{day}"
        assert job["run_after"] - job["created_at"] == timedelta(minutes=10)
        assert job_of(await retry(env, post)) == new  # Try again starts the tick's job now
        assert (await job_row(env.c.engine, new))["run_after"] <= await scalar(
            env.c.engine, "SELECT now()"
        )

        await sql(env.c.engine, "UPDATE jobs SET status = 'dead' WHERE id = :i", i=new)
        await review().recover(env.c.engine)
        assert await pending(env, post) == new  # once per UTC day
        await sql(
            env.c.engine,
            "UPDATE jobs SET dedupe_key = :k WHERE id = :i",
            k=f"post_regeneration:{post}:2020-01-01",
            i=new,
        )
        await review().recover(env.c.engine)
        next_day = await pending(env, post)
        assert next_day != new
        await sql(env.c.engine, "UPDATE jobs SET run_after = now() WHERE id = :i", i=next_day)
        (row,) = await run_jobs(env, rig, next_day)
        assert row["result"] == {"outcome": "regenerated", "post_id": str(post)}
        assert (await post_row(env, post))["status"] == "needs_review"

    @pytest.mark.parametrize("end", ["succeeded", "purged"])
    async def test_fr_g3_a_rewrite_that_skipped_or_is_gone_is_queued_again(
        self, end: str, env: Env, rig: Rig
    ) -> None:
        post, lost = await rejected(env, rig, end)
        await review().recover(env.c.engine)
        assert await pending(env, post) != lost

    @pytest.mark.parametrize("end", ["queued", "running", "cancelled"])
    async def test_fr_g3_a_waiting_or_cancelled_rewrite_is_left_alone(
        self, end: str, env: Env, rig: Rig
    ) -> None:
        post, _ = await rejected(env, rig, end)
        before = await state(env, post)
        await review().recover(env.c.engine)
        assert await state(env, post) == before

    async def test_fr_g3_a_past_or_close_slot_and_an_undone_rejection_are_left_alone(
        self, env: Env, rig: Rig
    ) -> None:
        post, _ = await rejected(env, rig)
        for minutes in (-1, 5):  # 5: the delayed rewrite would start after the slot
            await sql(
                env.c.engine,
                "UPDATE calendar_slots SET starts_at = now() + make_interval(mins => :m)",
                m=minutes,
            )
            before = await state(env, post)
            await review().recover(env.c.engine)
            assert await state(env, post) == before
        await sql(env.c.engine, "UPDATE calendar_slots SET starts_at = now() + interval '1 day'")
        assert (await undo(env, post)).status_code == 200
        before = await state(env, post)
        await review().recover(env.c.engine)
        assert await state(env, post) == before

    async def test_fr_g3_two_ticks_and_a_retry_at_once_leave_one_waiting_job(
        self, env: Env, rig: Rig
    ) -> None:
        post, _ = await rejected(env, rig)
        await asyncio.gather(
            review().recover(env.c.engine), review().recover(env.c.engine), retry(env, post)
        )
        (waiting,) = [j for j in await rewrites(env, post) if j["status"] == "queued"]
        assert await pending(env, post) == waiting["id"]

    async def test_fr_g3_a_retry_that_commits_before_the_ticks_lock_wins(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        post, _ = await rejected(env, rig)
        real = AsyncSession.scalars
        fired: list[uuid.UUID] = []

        async def scalars(self: Any, statement: Any, *a: Any, **kw: Any) -> Any:
            found = await real(self, statement, *a, **kw)
            if not fired and getattr(statement, "_for_update_arg", None) is not None:
                # What a lock granted on a row changed after the statement's snapshot looks like:
                # the post is locked, but already waits for another job.
                job = await add_job(env.c.engine, env.c.workspace_id, "post_regeneration")
                fired.append(job)
                await self.execute(
                    text("UPDATE posts SET pending_job_id = :j WHERE id = :p"),
                    {"j": job, "p": post},
                )
            return found

        monkeypatch.setattr(AsyncSession, "scalars", scalars)
        await review().recover(env.c.engine)
        assert fired
        assert await pending(env, post) == fired[0]
        assert len(await rewrites(env, post)) == 1


def job_of_post(r: httpx.Response) -> uuid.UUID:
    """The post_regeneration job a reject queued (PostOut.pending_job_id)."""
    assert r.status_code == 200, r.text
    return uuid.UUID(r.json()["pending_job_id"])


class TestFR_G4:
    async def test_fr_g4_20_bulk_approve_skips_blocked_reviewed_stale_and_foreign(
        self, env: Env, rig: Rig
    ) -> None:
        clean = await with_photo(env, rig, flags=[flag("ai_media_label")])
        blocked = await make_post(env, flags=[NO_VISUAL])
        gone = await with_photo(env, rig)
        await sql(
            env.c.engine,
            "UPDATE assets SET deleted_at = now() WHERE id = :i",
            i=(await variant(env, gone))["asset_id"],
        )
        approved = await with_photo(env, rig, status="approved")
        stale = await with_photo(env, rig)
        unknown = uuid.uuid4()
        url = f"/v1/workspaces/{env.c.workspace_id}/posts/approve"
        async with other_workspace(env.c) as ws:
            foreign = await make_post(
                env, workspace_id=ws, brand_id=await make_brand(env.c.engine, ws, HOME)
            )
            ours = (blocked, gone, approved, stale)
            before = {p: await state(env, p) for p in ours}
            foreign_before = await rows(
                env.c.engine, "SELECT status, version FROM posts WHERE id = :i", i=foreign
            )
            entries = [
                (clean, 1),
                (blocked, 1),
                (gone, 1),
                (approved, 1),
                (stale, 7),
                (foreign, 1),
                (unknown, 1),
            ]
            r = await call(
                env,
                "POST",
                url,
                {"posts": [{"post_id": str(p), "base_version": v} for p, v in entries]},
            )
            assert r.status_code == 200, r.text
            body = r.json()
            assert set(body) == {"approved", "skipped"}
            assert body["approved"] == [str(clean)]
            assert [(s["post_id"], s["code"]) for s in body["skipped"]] == [
                (str(blocked), "post_blocked"),
                (str(gone), "post_blocked"),
                (str(approved), "post_not_in_review"),
                (str(stale), "post_version_conflict"),
                (str(foreign), "post_not_found"),
                (str(unknown), "post_not_found"),
            ]
            for s in body["skipped"]:
                assert set(s) == {"post_id", "code", "message"}
                assert isinstance(s["message"], str) and s["message"]
            assert (
                await rows(
                    env.c.engine, "SELECT status, version FROM posts WHERE id = :i", i=foreign
                )
                == foreign_before
            )
            assert (
                await scalar(
                    env.c.engine, "SELECT count(*) FROM review_events WHERE post_id = :i", i=foreign
                )
                == 0
            )
        row = await post_row(env, clean)
        assert (row["status"], row["version"]) == ("approved", 2)
        (ev,) = await events(env, clean)
        assert (ev["kind"], ev["version"], ev["actor_id"]) == ("approve", 2, await user_of(env))
        for p in ours:
            after = await state(env, p)
            assert {**after, "jobs": 0} == {**before[p], "jobs": 0}

    async def test_fr_g4_20_bulk_approve_gives_each_post_its_own_event(
        self, env: Env, rig: Rig
    ) -> None:
        posts = [await with_photo(env, rig) for _ in range(3)]
        url = f"/v1/workspaces/{env.c.workspace_id}/posts/approve"
        r = await call(
            env, "POST", url, {"posts": [{"post_id": str(p), "base_version": 1} for p in posts]}
        )
        assert r.status_code == 200, r.text
        assert r.json() == {"approved": [str(p) for p in posts], "skipped": []}
        for p in posts:
            (ev,) = await events(env, p)
            assert (ev["kind"], ev["version"]) == ("approve", 2)

    async def test_fr_g4_20_bulk_approve_input_limits(self, env: Env, rig: Rig) -> None:
        post = await with_photo(env, rig)
        url = f"/v1/workspaces/{env.c.workspace_id}/posts/approve"
        before = await state(env, post)
        for entries in (
            [{"post_id": str(uuid.uuid4()), "base_version": 1} for _ in range(101)],
            [],
            [{"post_id": str(post), "base_version": 1}] * 2,
            [{"post_id": str(post), "base_version": 1, "colour": "red"}],
        ):
            r = await call(env, "POST", url, {"posts": entries})
            assert code(r) == (422, "validation_error")
        assert await state(env, post) == before
        r = await call(
            env,
            "POST",
            url,
            {"posts": [{"post_id": str(uuid.uuid4()), "base_version": 1} for _ in range(100)]},
        )
        assert r.status_code == 200, r.text
        assert len(r.json()["skipped"]) == 100


async def skip(env: Env, post_id: uuid.UUID, version: int, channel: str = "email") -> Any:
    """review.skip in its own session, as the signed-in editor."""
    async with AsyncSession(env.c.engine, expire_on_commit=False) as db:
        return await review().skip(
            db, env.c.workspace_id, await user_of(env), post_id, version, channel=channel
        )


class TestFR_G7_Skip:
    async def test_fr_g7_2_skip_moves_a_needs_review_post_to_skipped(
        self, env: Env, rig: Rig
    ) -> None:
        # Block flags do not stop a skip.
        post = await with_photo(env, rig, flags=[flag("moderation_text", "block")])
        await skip(env, post, 1)
        row = await post_row(env, post)
        assert (row["status"], row["version"], row["pending_job_id"]) == ("skipped", 2, None)
        (ev,) = await events(env, post)
        assert (ev["kind"], ev["version"], ev["channel"]) == ("skip", 2, "email")
        assert ev["actor_id"] == await user_of(env)

    async def test_fr_g7_2_skip_refuses_a_post_not_in_review(self, env: Env, rig: Rig) -> None:
        errors = importlib.import_module("app.core.errors")
        for status in ("approved", "skipped", "rejected"):
            post = await with_photo(env, rig, status=status)
            before = await state(env, post)
            with pytest.raises(errors.AppError) as exc:
                await skip(env, post, 1)
            assert (exc.value.status, exc.value.code) == (409, "post_not_in_review")
            assert await state(env, post) == before
        stale = await with_photo(env, rig)
        with pytest.raises(errors.AppError) as exc:
            await skip(env, stale, 2)
        assert (exc.value.status, exc.value.code) == (409, "post_version_conflict")

    async def test_fr_g7_2_undo_returns_a_skipped_post_within_ten_minutes(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        post = await with_photo(env, rig)
        await skip(env, post, 1)
        (ev,) = await events(env, post)
        pin(monkeypatch, ev["created_at"] + timedelta(minutes=10))
        r = await undo(env, post)
        assert r.status_code == 200, r.text
        row = await post_row(env, post)
        assert (row["status"], row["version"]) == ("needs_review", 3)
        assert [(e["kind"], e["channel"]) for e in await events(env, post)] == [
            ("skip", "email"),
            ("undo", "app"),
        ]

    async def test_fr_g7_2_undo_of_a_skip_after_ten_minutes_is_unavailable(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        post = await with_photo(env, rig)
        await skip(env, post, 1)
        (ev,) = await events(env, post)
        pin(monkeypatch, ev["created_at"] + timedelta(minutes=10, seconds=1))
        before = await state(env, post)
        r = await undo(env, post)
        assert code(r) == (409, "undo_unavailable")
        assert await state(env, post) == before

    async def test_fr_g7_2_app_approvals_and_undos_still_write_channel_app(
        self, env: Env, rig: Rig
    ) -> None:
        post = await with_photo(env, rig)
        assert (await approve(env, post)).status_code == 200
        assert (await undo(env, post)).status_code == 200
        assert [(e["kind"], e["channel"]) for e in await events(env, post)] == [
            ("approve", "app"),
            ("undo", "app"),
        ]


# FR-I7: the caption limit counts each link at its shortened length.
LINK_ORIGIN = "http://localhost:5110"  # the default link origin: a short URL is 35 characters


@pytest.fixture
def link_origin(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    get_settings = importlib.import_module("app.core.settings").get_settings
    monkeypatch.delenv("APP_LINK_DOMAIN", raising=False)
    monkeypatch.setenv("PUBLIC_API_URL", LINK_ORIGIN)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class TestFR_I7:
    async def test_fr_i7_6_a_caption_too_long_once_shortened_is_422(
        self, env: Env, link_origin: None
    ) -> None:
        post = await make_post(env)
        text = "y" * 2180 + " http://a.co"
        assert len(pg().compose("instagram", text, ["ramen"])) == 2200  # fits as written
        before = await state(env, post)
        r = await edit(env, post, ig(text=text, hashtags=["#ramen"]))
        assert r.status_code == 422, r.text
        assert code(r) == (422, "caption_too_long"), r.text
        length = importlib.import_module("app.services.links").published_length(
            "instagram", text, ["ramen"]
        )
        assert length == 2200 - len("http://a.co") + 35
        assert details(r) == {"limit": 2200, "length": length}
        assert await state(env, post) == before

    async def test_fr_i7_6_a_caption_that_fits_once_shortened_is_accepted(
        self, env: Env, link_origin: None
    ) -> None:
        post = await make_post(env)
        url = "https://ex.com/" + "p" * 85  # 100 characters
        text = "x" * 2150 + " " + url
        assert len(pg().compose("instagram", text, ["ramen"])) > 2200  # over as written
        r = await edit(env, post, ig(text=text, hashtags=["#ramen"]))
        assert r.status_code == 200, r.text
        assert (await variant(env, post))["text"] == text  # stored with the original URL


# FR-E4: posts whose variant is an overlay composite of a photo.
async def arow(env: Env, asset_id: uuid.UUID) -> dict[str, Any]:
    (row,) = await rows(env.c.engine, "SELECT * FROM assets WHERE id = :i", i=asset_id)
    return row


async def gen_post(env: Env, rig: Rig, days: int = 3) -> tuple[uuid.UUID, dict[str, Any]]:
    """A post the job wrote, and the overlay composite row its variant uses."""
    row = await go(env, rig, await add_slot(env, days=days))
    post = uuid.UUID(str(row["result"]["post_id"]))
    comp = await arow(env, (await variant(env, post))["asset_id"])
    assert comp["variant"] == "overlay", comp["variant"]
    return post, comp


async def regen(
    env: Env, rig: Rig, post: uuid.UUID, reasons: list[str] | None = None
) -> dict[str, Any]:
    job = job_of_post(await reject(env, post, reasons=reasons, note=None))
    (row,) = await run_jobs(env, rig, job)
    assert row["result"] == {"outcome": "regenerated", "post_id": str(post)}
    return row


def spy_avoid(monkeypatch: pytest.MonkeyPatch) -> list[list[uuid.UUID]]:
    """The `avoid_assets` of every post_generation.draft call from now on."""
    seen: list[list[uuid.UUID]] = []
    original = pg().draft

    async def spy(*a: Any, **kw: Any) -> Any:
        seen.append(list(kw.get("avoid_assets", ())))
        return await original(*a, **kw)

    monkeypatch.setattr(pg(), "draft", spy)
    return seen


class TestFR_E4:
    async def test_fr_e4_9_a_regeneration_that_skips_discards_its_composite(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        base = await photo(env, rig, alt=OLD_ALT)
        post = await make_post(env, asset_id=base)
        regen_job = job_of_post(await reject(env, post))
        original = pg().check_variant
        undone: list[int] = []

        async def undo_then_check(*a: Any, **kw: Any) -> Any:
            if not undone:  # the post moves on while the new version is being checked
                async with asyncio.timeout(10):
                    undone.append((await undo(env, post)).status_code)
            return await original(*a, **kw)

        monkeypatch.setattr(pg(), "check_variant", undo_then_check)
        (row,) = await run_jobs(env, rig, regen_job)
        assert undone == [200]
        assert row["result"] == {"outcome": "skipped"}
        made = await rows(env.c.engine, "SELECT * FROM assets WHERE variant = 'overlay'")
        assert len(made) == 1
        assert made[0]["parent_id"] == base
        assert made[0]["deleted_at"] is not None
        assert (await variant(env, post))["asset_id"] == base

    async def test_fr_e4_10_the_asset_post_and_queue_reads_survive_a_composite(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        base = await photo(env, rig, source="owner", alt=OLD_ALT)
        post, comp = await gen_post(env, rig)
        h = f"/v1/assets/{base}"
        r = await call(env, "GET", f"/v1/assets/{comp['id']}")
        assert r.status_code == 200, r.text
        assert r.json()["variant"] == "overlay"
        r = await call(env, "GET", h)
        assert r.status_code == 200, r.text
        assert "overlay" not in [d["variant"] for d in r.json()["derived"]]
        r = await call(env, "GET", f"/v1/posts/{post}")
        assert r.status_code == 200, r.text
        assert r.json()["variants"][0]["asset_id"] == str(comp["id"])
        r = await call(env, "GET", f"/v1/workspaces/{env.c.workspace_id}/review-queue")
        assert r.status_code == 200, r.text
        assert str(post) in r.text

    async def test_fr_e4_12_a_reject_without_bad_image_swaps_the_composite(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        base = await photo(env, rig, source="owner", alt=OLD_ALT)
        post, old = await gen_post(env, rig)
        await regen(env, rig, post)
        new = await arow(env, (await variant(env, post))["asset_id"])
        assert (new["variant"], new["parent_id"]) == ("overlay", base)
        assert new["id"] != old["id"]
        assert (await arow(env, old["id"]))["deleted_at"] is not None
        assert (await arow(env, base))["deleted_at"] is None
        assert new["deleted_at"] is None

    async def test_fr_e4_12_bad_image_avoids_the_photo_not_its_composite(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        first = await photo(env, rig, source="owner", alt=OLD_ALT)  # the top tier
        second = await photo(env, rig, source="uploaded", alt="Other", colour="blue")
        post, old = await gen_post(env, rig)
        assert old["parent_id"] == first
        seen = spy_avoid(monkeypatch)
        await regen(env, rig, post, ["bad_image"])
        assert seen == [[first]]
        new = await arow(env, (await variant(env, post))["asset_id"])
        assert (new["variant"], new["parent_id"]) == ("overlay", second)
        assert (await arow(env, old["id"]))["deleted_at"] is not None
        assert (await arow(env, first))["deleted_at"] is None

    async def test_fr_e4_12_bad_image_with_one_photo_leaves_the_photo_and_drops_the_composite(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        only = await photo(env, rig, source="owner", alt=OLD_ALT)
        post, old = await gen_post(env, rig)
        seen = spy_avoid(monkeypatch)
        await regen(env, rig, post, ["bad_image"])
        assert seen == [[only]]
        v = await variant(env, post)
        assert v["visual_source"] in ("generated", "none")
        assert v["asset_id"] != old["id"]
        assert (await arow(env, old["id"]))["deleted_at"] is not None
        assert (await arow(env, only))["deleted_at"] is None

    async def test_fr_e4_12_a_regeneration_while_the_photo_is_deleted_outlives_its_restore(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        base = await photo(env, rig, source="owner", alt=OLD_ALT)
        post, old = await gen_post(env, rig)
        assert (await call(env, "DELETE", f"/v1/assets/{base}")).status_code == 204
        await regen(env, rig, post)
        assert (await variant(env, post))["asset_id"] != old["id"]
        assert (await call(env, "POST", f"/v1/assets/{base}/restore")).status_code == 200
        assert (await arow(env, base))["deleted_at"] is None
        assert (await arow(env, old["id"]))["deleted_at"] is not None

    async def test_fr_e4_12_a_regenerated_video_draft_drops_the_old_composite(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        photos = [await photo(env, rig, source="owner", alt=OLD_ALT) for _ in range(3)]
        post, old = await gen_post(env, rig)
        await sql(env.c.engine, "UPDATE calendar_slots SET format = 'video'")
        await regen(env, rig, post)
        assert (await post_row(env, post))["status"] == "generating"
        now = await arow(env, (await variant(env, post))["asset_id"])
        assert (now["variant"], now["id"] in photos) == ("original", True)
        assert (await arow(env, old["id"]))["deleted_at"] is not None
        for p in photos:
            assert (await arow(env, p))["deleted_at"] is None

    async def test_fr_e4_13_a_text_edit_reverts_to_the_plain_photo(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        base = await photo(env, rig, source="owner", alt=OLD_ALT)
        post, comp = await gen_post(env, rig)
        before = await variant(env, post)
        r = await edit(env, post, ig(text="A different caption for this post."))
        assert r.status_code == 200, r.text
        v = await variant(env, post)
        assert v["asset_id"] == base
        assert (v["visual_source"], v["ai_generated"]) == (
            before["visual_source"],
            before["ai_generated"],
        )
        assert (await arow(env, comp["id"]))["deleted_at"] is not None
        assert (await arow(env, base))["deleted_at"] is None
        (ev,) = [e for e in await events(env, post) if e["kind"] == "edit"]
        want = {
            "field": "asset_id",
            "platform": "instagram",
            "from": str(comp["id"]),
            "to": str(base),
        }
        assert want in ev["diff"]

    async def test_fr_e4_13_a_text_edit_while_the_photo_is_deleted_outlives_its_restore(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        base = await photo(env, rig, source="owner", alt=OLD_ALT)
        post, comp = await gen_post(env, rig)
        assert (await call(env, "DELETE", f"/v1/assets/{base}")).status_code == 204
        r = await edit(env, post, ig(text="A different caption for this post."))
        assert r.status_code == 200, r.text
        assert (await variant(env, post))["asset_id"] == base
        assert (await call(env, "POST", f"/v1/assets/{base}/restore")).status_code == 200
        assert (await arow(env, base))["deleted_at"] is None
        assert (await arow(env, comp["id"]))["deleted_at"] is not None

    async def test_fr_e4_13_swapping_the_photo_uses_the_new_one_plain(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        await photo(env, rig, source="owner", alt=OLD_ALT)
        other = await photo(env, rig, source="uploaded", alt="Other", colour="blue")
        post, comp = await gen_post(env, rig)
        r = await edit(env, post, ig(asset_id=str(other), alt_text="Another photo"))
        assert r.status_code == 200, r.text
        v = await variant(env, post)
        assert (v["asset_id"], v["visual_source"]) == (other, "uploaded")
        assert (await arow(env, comp["id"]))["deleted_at"] is not None

    async def test_fr_e4_13_an_edit_of_tags_only_keeps_the_composite(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        await photo(env, rig, source="owner", alt=OLD_ALT)
        post, comp = await gen_post(env, rig)
        tags = ["one", "two", "three", "four", "five"]
        r = await edit(
            env, post, ig(hashtags=tags, first_comment="New comment", alt_text="New alt")
        )
        assert r.status_code == 200, r.text
        assert (await variant(env, post))["asset_id"] == comp["id"]
        assert (await arow(env, comp["id"]))["deleted_at"] is None

    async def test_fr_e4_13_resending_the_composites_own_id_is_no_change(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        await photo(env, rig, source="owner", alt=OLD_ALT)
        post, comp = await gen_post(env, rig)
        tags = ["one", "two", "three", "four", "five"]
        r = await edit(env, post, ig(asset_id=str(comp["id"]), hashtags=tags))
        assert r.status_code == 200, r.text
        assert (await variant(env, post))["asset_id"] == comp["id"]
        assert (await arow(env, comp["id"]))["deleted_at"] is None
