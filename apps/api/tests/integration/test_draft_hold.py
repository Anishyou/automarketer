"""Holding a new brand's drafts for its owner photos (FR-E1, FR-N1) and the photo_repick job that
puts those photos into unapproved drafts (FR-N2)."""

import asyncio
import importlib
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from tests.conftest import Committed
from tests.helpers import (
    add_job,
    alembic_config,
    as_,
    client_for,
    default_handlers,
    job_row,
    make_app,
    make_worker,
    sql,
)
from tests.integration.test_calendar import Env, rows, scalar
from tests.integration.test_crawl_job import HOME, make_brand, other_workspace
from tests.integration.test_photo_requests_api import email_error, exif_jpeg
from tests.integration.test_post_generation import Rig, add_asset, rig
from tests.integration.test_post_writing import DAY, HOUR, isolate, jobs_of, mkslot, slot_ids
from tests.integration.test_review import (
    approve,
    code,
    events,
    make_post,
    pending,
    post_row,
    ready,
    run_jobs,
    slot_time,
    state,
    user_of,
    variant,
)

__all__ = ["isolate", "rig"]  # fixtures shared with the neighbouring test modules

MINUTE = timedelta(minutes=1)
SETTLE = 10 * MINUTE
NO_PHOTO_GENERATED = "No real photo yet, so an AI image was made."
NO_PHOTO_NONE = "No image: there is no real photo yet, and this workspace never uses AI."
ONE_IMAGE = " It is planned as one image, because videos are made only from real photos."
DELIBERATE_AI = (
    "AI image: the post isn't about the brand's real products or people, and this workspace "
    "allows AI images."
)


def pg() -> Any:
    return importlib.import_module("app.services.post_generation")


def review() -> Any:
    return importlib.import_module("app.services.review")


class HoldEnv(Env):
    app: Any

    async def hold(self, offset: timedelta | None, brand_id: uuid.UUID | None = None) -> Any:
        """Sets drafts_held_until to the database's now() plus `offset`, or NULL."""
        await sql(
            self.c.engine,
            "UPDATE brands SET drafts_held_until = now() + :o WHERE id = :i",
            o=offset,
            i=brand_id or self.brand_id,
        )
        return await self.held(brand_id)

    async def held(self, brand_id: uuid.UUID | None = None) -> Any:
        return await scalar(
            self.c.engine,
            "SELECT drafts_held_until FROM brands WHERE id = :i",
            i=brand_id or self.brand_id,
        )

    async def settles(self) -> bool:
        """The hold ends SETTLE from now."""
        left: timedelta = await scalar(
            self.c.engine,
            "SELECT drafts_held_until - now() FROM brands WHERE id = :i",
            i=self.brand_id,
        )
        return abs(left - SETTLE) < timedelta(seconds=5)

    async def ask(self, **body: Any) -> httpx.Response:
        payload = {"email": "owner@example.com", "brand_name": "Nori Kitchen", **body}
        return await self.req("POST", "/photo-requests", json=payload)

    async def link(self, **body: Any) -> tuple[str, dict[str, Any]]:
        r = await self.ask(**body)
        assert r.status_code == 201, r.text
        data: dict[str, Any] = r.json()
        return str(data["url"]).rsplit("/p/", 1)[1], data

    async def upload(self, token: str, data: bytes | None = None, **form: str) -> httpx.Response:
        return await self.client.post(
            f"/v1/photo-requests/{token}/files",
            files={"file": ("a.jpg", data or exif_jpeg(), "image/jpeg")},
            data=form,
        )

    async def skip(self, token: str | None = None) -> httpx.Response:
        return await self.req("POST", "/photo-requests/skip", token=token)

    async def repicks(self) -> list[dict[str, Any]]:
        return await rows(
            self.c.engine,
            "SELECT * FROM jobs WHERE workspace_id = :w AND type = 'photo_repick' ORDER BY id",
            w=self.c.workspace_id,
        )

    async def repick(self) -> dict[str, Any]:
        """Runs one photo_repick job for the brand through the worker."""
        e = self.c.engine
        await sql(e, "UPDATE jobs SET status = 'succeeded' WHERE status = 'queued'")
        job = await add_job(
            e, self.c.workspace_id, "photo_repick", {"brand_id": str(self.brand_id)}
        )
        assert await make_worker(e, handlers=default_handlers()).run_once() is True
        row = await job_row(e, job)
        assert row["status"] == "succeeded", row["error"]
        result: dict[str, Any] = row["result"]
        return result


@pytest.fixture
async def env(committed: Committed, tmp_path: Path) -> AsyncIterator[HoldEnv]:
    app = make_app(storage_local_root=tmp_path)

    async def override() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(committed.engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[importlib.import_module("app.db.session").get_db] = override
    async with client_for(app) as client:
        client.base_url = httpx.URL("https://test")
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        e = HoldEnv(committed, client, await committed.sign_in("editor"), brand_id)
        e.app = app
        yield e


class TestFrE1DraftHold:
    async def test_fr_e1_migration_leaves_existing_brands_unheld(self, database_url: str) -> None:
        script = ScriptDirectory.from_config(alembic_config())
        (rev,) = [
            r
            for r in script.walk_revisions()
            if str(r.path).endswith("_brand_drafts_held_until.py")
        ]
        with pytest.raises(NotImplementedError):
            rev.module.downgrade()
        name = f"mig_{uuid.uuid4().hex[:12]}"
        server = make_url(database_url)
        fresh_url = server.set(database=name).render_as_string(hide_password=False)
        admin = create_async_engine(server, isolation_level="AUTOCOMMIT", poolclass=NullPool)
        fresh = create_async_engine(fresh_url, poolclass=NullPool)
        try:
            async with admin.connect() as conn:
                await conn.execute(text(f'CREATE DATABASE "{name}"'))
            cfg = alembic_config(fresh_url)
            await asyncio.to_thread(command.upgrade, cfg, str(rev.down_revision))
            ws, brand = uuid.uuid4(), uuid.uuid4()
            await sql(fresh, "INSERT INTO workspaces (id, name) VALUES (:i, 'Old')", i=ws)
            await sql(fresh, "INSERT INTO brands (id, workspace_id) VALUES (:i, :w)", i=brand, w=ws)
            await asyncio.to_thread(command.upgrade, cfg, "head")
            assert await rows(fresh, "SELECT id, drafts_held_until FROM brands") == [
                {"id": brand, "drafts_held_until": None}
            ]
            assert await rows(
                fresh,
                "SELECT data_type, is_nullable, column_default FROM information_schema.columns"
                " WHERE table_name = 'brands' AND column_name = 'drafts_held_until'",
            ) == [
                {
                    "data_type": "timestamp with time zone",
                    "is_nullable": "YES",
                    "column_default": None,
                }
            ]
        finally:
            await fresh.dispose()
            async with admin.connect() as conn:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            await admin.dispose()

    @pytest.mark.parametrize(
        ("path", "body"),
        [
            ("", {"url": "https://example.com"}),
            ("/manual", {"name": "Nori", "description": "Sushi.", "vertical": "restaurant"}),
        ],
    )
    async def test_fr_e1_new_brand_is_held_7_days(
        self, env: HoldEnv, path: str, body: dict[str, str]
    ) -> None:
        r = await env.client.post(
            f"/v1/workspaces/{env.c.workspace_id}/brands{path}", json=body, headers=as_(env.token)
        )
        assert r.status_code == 202, r.text
        held = await env.held(uuid.UUID(r.json()["brand_id"]))
        assert abs(held - (datetime.now(UTC) + 7 * DAY)) < MINUTE

    async def test_fr_e1_tick_skips_held_brand(self, env: HoldEnv) -> None:
        e, ws = env.c.engine, env.c.workspace_id
        free = await make_brand(e, ws, HOME)
        held_slot = await mkslot(e, ws, env.brand_id, HOUR)
        free_slot = await mkslot(e, ws, free, 2 * HOUR)
        await env.hold(DAY)
        assert await pg().schedule(e) == 1
        assert await slot_ids(e, ws) == [str(free_slot)]
        await env.hold(-MINUTE)  # the hold ran out
        assert await pg().schedule(e) == 1
        assert await slot_ids(e, ws) == [str(free_slot), str(held_slot)]

    async def test_fr_e1_hold_is_read_again_under_the_lock(
        self, env: HoldEnv, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        e, ws = env.c.engine, env.c.workspace_id
        await mkslot(e, ws, env.brand_id, HOUR)
        room = pg().room

        async def held_meanwhile(*args: Any) -> Any:
            await env.hold(DAY)
            return await room(*args)

        monkeypatch.setattr(pg(), "room", held_meanwhile)
        assert await pg().schedule(e) == 0
        assert await env.held() is not None  # the workspace was picked, so the wrapper ran
        assert await jobs_of(e, ws) == []

    async def test_fr_e1_write_posts_and_generate_ignore_the_hold(self, env: HoldEnv) -> None:
        await env.ready()
        e, ws = env.c.engine, env.c.workspace_id
        slots = [await mkslot(e, ws, env.brand_id, n * DAY) for n in (1, 2)]
        await env.hold(DAY)
        r = await env.client.post(f"/v1/calendar-slots/{slots[0]}/generate", headers=as_(env.token))
        assert r.status_code == 202, r.text
        assert await slot_ids(e, ws) == [str(slots[0])]
        r = await env.req("POST", "/posts/generate")
        assert r.status_code == 202, r.text
        assert r.json()["queued"] == 1  # the slot without a job yet
        assert await slot_ids(e, ws) == [str(s) for s in slots]


class TestFrN1PhotoHold:
    async def test_fr_n1_request_moves_the_hold_to_its_expiry(self, env: HoldEnv) -> None:
        await env.hold(DAY)
        _, body = await env.link()
        assert await env.held() == datetime.fromisoformat(body["expires_at"])

    @pytest.mark.parametrize("offset", [None, -HOUR])
    async def test_fr_n1_request_never_holds_an_unheld_brand(
        self, env: HoldEnv, offset: timedelta | None
    ) -> None:
        before = await env.hold(offset)
        await env.link()
        assert await env.held() == before

    async def test_fr_n1_failed_email_leaves_the_hold(self, env: HoldEnv) -> None:
        class Broken:
            async def send(self, email: Any) -> None:
                raise email_error()("down")

        before = await env.hold(DAY)
        env.app.state.email = Broken()
        assert code(await env.ask()) == (502, "email_failed")
        assert await env.held() == before

    async def test_fr_n1_second_request_after_a_file_keeps_the_settle(self, env: HoldEnv) -> None:
        await env.hold(DAY)
        token, _ = await env.link()
        assert (await env.upload(token)).status_code == 201
        settling = await env.held()
        assert await env.settles()
        await env.link()
        assert await env.held() == settling

    async def test_fr_n1_each_file_moves_the_hold_to_the_settle(self, env: HoldEnv) -> None:
        token, _ = await env.link()
        for minutes in (2, 3):
            before = await env.hold(minutes * MINUTE)
            assert (await env.upload(token)).status_code == 201
            assert await env.settles()
            assert await env.held() > before

    @pytest.mark.parametrize("offset", [None, -HOUR])
    async def test_fr_n1_file_never_holds_an_unheld_brand(
        self, env: HoldEnv, offset: timedelta | None
    ) -> None:
        token, _ = await env.link()
        before = await env.hold(offset)
        assert (await env.upload(token)).status_code == 201
        assert await env.held() == before

    async def test_fr_n1_file_after_a_skip_leaves_the_brand_unheld(self, env: HoldEnv) -> None:
        await env.hold(DAY)
        token, _ = await env.link()
        assert (await env.skip()).status_code == 204
        assert (await env.upload(token)).status_code == 201
        assert await env.held() is None

    @pytest.mark.parametrize("case", ["unsupported", "wrong_pin", "expired"])
    async def test_fr_n1_refused_file_changes_neither_hold_nor_jobs(
        self, env: HoldEnv, case: str
    ) -> None:
        token, body = await env.link(pin=True)
        before = await env.hold(2 * MINUTE)
        pin, data, want = body["pin"], None, (0, "")
        if case == "unsupported":
            data, want = b"%PDF-1.4\n" + b"0" * 64, (415, "unsupported_media_type")
        elif case == "wrong_pin":
            pin, want = "0000" if pin != "0000" else "1111", (422, "wrong_pin")
        else:
            await sql(env.c.engine, "UPDATE photo_requests SET expires_at = now()")
            want = (410, "photo_request_expired")
        assert code(await env.upload(token, data, pin=pin)) == want
        assert await env.held() == before
        assert await rows(env.c.engine, "SELECT id FROM jobs WHERE status = 'queued'") == []
        failures = await scalar(env.c.engine, "SELECT pin_failures FROM photo_requests")
        assert failures == (1 if case == "wrong_pin" else 0)

    async def test_fr_n1_skip_releases_the_hold_and_the_tick_writes(self, env: HoldEnv) -> None:
        e, ws = env.c.engine, env.c.workspace_id
        slot = await mkslot(e, ws, env.brand_id, HOUR)
        await env.hold(DAY)
        assert await pg().schedule(e) == 0
        for _ in range(2):
            assert (await env.skip()).status_code == 204
            assert await env.held() is None
        assert await pg().schedule(e) == 1
        assert await slot_ids(e, ws) == [str(slot)]

    async def test_fr_n1_skip_refuses_viewers_and_other_brands(self, env: HoldEnv) -> None:
        before = await env.hold(DAY)
        assert (await env.skip(await env.c.sign_in("viewer"))).status_code == 403
        async with other_workspace(env.c) as ws:
            foreign = await make_brand(env.c.engine, ws, HOME)
            for brand_id in (foreign, uuid.uuid4()):
                r = await env.client.post(
                    f"/v1/brands/{brand_id}/photo-requests/skip", headers=as_(env.token)
                )
                assert code(r) == (404, "brand_not_found")
        assert await env.held() == before

    async def test_fr_n1_skip_of_a_brand_deleted_after_authorize_is_404(self, env: HoldEnv) -> None:
        errors = importlib.import_module("app.core.errors")
        requests = importlib.import_module("app.services.photo_requests")
        async with AsyncSession(env.c.engine) as s:
            with pytest.raises(errors.AppError) as caught:
                await requests.skip(s, env.c.workspace_id, uuid.uuid4())
        assert (caught.value.status, caught.value.code) == (404, "brand_not_found")

    @pytest.mark.parametrize("ended", ["status = 'succeeded'", "cancel_requested = true"])
    async def test_fr_n1_files_share_one_waiting_repick_job(self, env: HoldEnv, ended: str) -> None:
        token, _ = await env.link()
        assert (await env.upload(token)).status_code == 201
        (job,) = await env.repicks()
        assert job["payload"] == {"brand_id": str(env.brand_id)}
        assert job["max_attempts"] == 3
        assert abs(job["run_after"] - (datetime.now(UTC) + SETTLE)) < timedelta(seconds=5)
        assert (await env.upload(token)).status_code == 201
        assert [j["id"] for j in await env.repicks()] == [job["id"]]
        await sql(env.c.engine, f"UPDATE jobs SET {ended} WHERE id = :i", i=job["id"])  # noqa: S608
        assert (await env.upload(token)).status_code == 201
        assert len(await env.repicks()) == 2


async def draft(env: HoldEnv, source: str, reason: str = "Real photo.", **kw: Any) -> uuid.UUID:
    """A post in review whose instagram variant shows a `source` visual for `reason`."""
    post = await make_post(env, source=source, **kw)
    await sql(
        env.c.engine,
        "UPDATE post_variants SET visual_reason = :r WHERE post_id = :i",
        r=reason,
        i=post,
    )
    return post


async def crawled(env: HoldEnv, rig: Rig, **kw: Any) -> uuid.UUID:
    asset, _ = await add_asset(env, rig, source="crawled")
    return await draft(env, "crawled", asset_id=asset, **kw)


async def owner_photo(env: HoldEnv, rig: Rig, **kw: Any) -> uuid.UUID:
    asset, _ = await add_asset(env, rig, "blue", source="owner", **kw)
    return asset


class TestFrN2Repick:
    async def test_fr_n2_repick_swaps_a_crawled_composite_for_the_owner_photo(
        self, env: HoldEnv, rig: Rig
    ) -> None:
        await ready(env)
        e = env.c.engine
        base, _ = await add_asset(env, rig, source="crawled")
        composite, _ = await add_asset(env, rig, source="crawled", parent_id=base)
        await sql(e, "UPDATE assets SET variant = 'overlay' WHERE id = :i", i=composite)
        post = await draft(env, "crawled", asset_id=composite)
        photo = await owner_photo(env, rig)
        token = await self.approval_token(env, post)
        before, slot = await variant(env, post), await slot_time(env, post)

        assert await env.repick() == {"outcome": "repicked", "posts": 1}

        after = await variant(env, post)
        changed = {k for k in after if after[k] != before[k]} - {"updated_at"}
        assert changed == {"asset_id", "visual_source", "visual_reason", "review_flags"}
        assert (after["asset_id"], after["visual_source"]) == (photo, "owner")
        assert after["ai_generated"] is False
        assert after["visual_reason"] == pg().OWNER_PHOTO_ARRIVED
        assert after["visual_reason"].endswith("Check the photo description.")
        assert [f["code"] for f in after["review_flags"]] == ["recheck_pending"]
        assert await slot_time(env, post) == slot
        (event,) = await events(env, post)
        assert (event["kind"], event["actor_id"]) == ("edit", None)
        assert event["diff"] == [
            {
                "field": "asset_id",
                "platform": "instagram",
                "from": str(composite),
                "to": str(photo),
            }
        ]
        row = await post_row(env, post)
        assert (row["status"], row["version"]) == ("needs_review", 2)
        check = await pending(env, post)
        job = await job_row(e, check)
        assert (job["type"], job["status"]) == ("review_check", "queued")
        assert job["payload"] == {"post_id": str(post), "version": 2}
        gone = "SELECT deleted_at IS NOT NULL FROM assets WHERE id = :i"
        assert await scalar(e, gone, i=composite) is True
        assert await scalar(e, gone, i=base) is False

        # What a reviewer or an email reader saw before the swap no longer counts.
        assert code(await approve(env, post, 1)) == (409, "post_version_conflict")
        tap = await env.client.post(f"/v1/approval-links/{token}")
        assert tap.status_code == 200, tap.text
        assert tap.json()["state"] == "changed"
        assert (await post_row(env, post))["status"] == "needs_review"

        await run_jobs(env, rig, check)
        flags = [f["code"] for f in (await variant(env, post))["review_flags"]]
        assert "recheck_pending" not in flags
        assert (await approve(env, post, 2)).status_code == 200

    async def test_fr_c3_repick_takes_the_alt_text_of_the_owner_photo(
        self, env: HoldEnv, rig: Rig
    ) -> None:
        await ready(env)
        old, _ = await add_asset(env, rig, source="crawled")
        post = await draft(env, "crawled", asset_id=old)
        before = (await variant(env, post))["alt_text"]
        photo = await owner_photo(env, rig)
        await sql(env.c.engine, "UPDATE assets SET alt_text = 'Our bar' WHERE id = :i", i=photo)
        assert await env.repick() == {"outcome": "repicked", "posts": 1}
        assert (await variant(env, post))["alt_text"] == "Our bar"
        (event,) = await events(env, post)
        assert {"field": "alt_text", "platform": "instagram", "from": before, "to": "Our bar"} in (
            event["diff"]
        )

    async def approval_token(self, env: HoldEnv, post_id: uuid.UUID) -> str:
        """The Approve token of a digest email sent for the post as it is now."""
        links = importlib.import_module("app.services.approval.links")
        async with AsyncSession(env.c.engine, expire_on_commit=False) as s:
            post = await s.get_one(importlib.import_module("app.domain.posts").Post, post_id)
            link = importlib.import_module("app.domain.approvals").ApprovalLink(
                workspace_id=env.c.workspace_id,
                post_id=post_id,
                user_id=await user_of(env),
                post_version=post.version,
                shown=links.shown_of(post),
                total=1,
                blocked=0,
                expires_at=datetime.now(UTC) + DAY,
                sent_at=datetime.now(UTC),
            )
            s.add(link)
            await s.commit()
            token: str = links.token(link, "approve")
        return token

    @pytest.mark.parametrize(
        ("source", "reason"),
        [
            ("generated", NO_PHOTO_GENERATED),
            ("generated", NO_PHOTO_GENERATED + ONE_IMAGE),
            ("none", NO_PHOTO_NONE),
            ("none", NO_PHOTO_NONE + ONE_IMAGE),
        ],
    )
    async def test_fr_n2_repick_swaps_drafts_made_without_a_real_photo(
        self, env: HoldEnv, rig: Rig, source: str, reason: str
    ) -> None:
        photo = await owner_photo(env, rig)
        asset = (await add_asset(env, rig, source=source))[0] if source == "generated" else None
        post = await draft(env, source, reason, asset_id=asset)
        assert await env.repick() == {"outcome": "repicked", "posts": 1}
        after = await variant(env, post)
        assert (after["asset_id"], after["visual_source"]) == (photo, "owner")
        assert after["ai_generated"] is False

    @pytest.mark.parametrize(
        ("source", "reason"),
        [
            ("generated", DELIBERATE_AI),
            ("owner", "Real photo."),
            ("uploaded", "Real photo."),
            ("crawled", "Chosen by a reviewer."),
        ],
    )
    async def test_fr_n2_repick_leaves_chosen_visuals(
        self, env: HoldEnv, rig: Rig, source: str, reason: str
    ) -> None:
        asset, _ = await add_asset(env, rig, source=source)
        await owner_photo(env, rig)
        post = await draft(env, source, reason, asset_id=asset)
        await self.untouched(env, post)

    async def test_fr_n2_repick_leaves_a_rendered_video(self, env: HoldEnv, rig: Rig) -> None:
        await owner_photo(env, rig)
        video, _ = await add_asset(env, rig, source="crawled", type="video", data=b"mp4")
        await sql(
            env.c.engine,
            "UPDATE assets SET provider = 'video_render', model = 'slideshow',"
            " prompt_used = '[]' WHERE id = :i",
            i=video,
        )
        await self.untouched(env, await draft(env, "crawled", asset_id=video))

    @pytest.mark.parametrize(
        "status", ["approved", "scheduled", "rejected", "generating", "skipped"]
    )
    async def test_fr_n2_repick_leaves_posts_out_of_review(
        self, env: HoldEnv, rig: Rig, status: str
    ) -> None:
        await owner_photo(env, rig)
        await self.untouched(env, await crawled(env, rig, status=status))

    async def test_fr_n2_repick_leaves_another_brands_post(self, env: HoldEnv, rig: Rig) -> None:
        await owner_photo(env, rig)
        other = await make_brand(env.c.engine, env.c.workspace_id, HOME)
        await self.untouched(env, await crawled(env, rig, brand_id=other))

    async def untouched(self, env: HoldEnv, post: uuid.UUID) -> None:
        before = await state(env, post)
        assert await env.repick() == {"outcome": "repicked", "posts": 0}
        after = await state(env, post)
        assert after == {**before, "jobs": before["jobs"] + 1}  # the photo_repick job itself

    async def test_fr_n2_repick_spreads_the_owner_photos(self, env: HoldEnv, rig: Rig) -> None:
        posts = [await crawled(env, rig, days=d) for d in (2, 3)]
        photos = {await owner_photo(env, rig) for _ in range(2)}
        assert await env.repick() == {"outcome": "repicked", "posts": 2}
        assert {(await variant(env, p))["asset_id"] for p in posts} == photos

    @pytest.mark.parametrize("deleted_owner_photo", [False, True])
    async def test_fr_n2_repick_without_a_live_owner_photo_changes_nothing(
        self, env: HoldEnv, rig: Rig, deleted_owner_photo: bool
    ) -> None:
        if deleted_owner_photo:
            await owner_photo(env, rig, deleted=True)
        await self.untouched(env, await crawled(env, rig))

    @pytest.mark.parametrize("meanwhile", ["approved", "deleted"])
    async def test_fr_n2_repick_reads_the_post_again_under_its_lock(
        self, env: HoldEnv, rig: Rig, monkeypatch: pytest.MonkeyPatch, meanwhile: str
    ) -> None:
        e, ws = env.c.engine, env.c.workspace_id
        await owner_photo(env, rig)
        post = await crawled(env, rig)
        user = await user_of(env)
        before = await variant(env, post)
        read = review()._repick_candidates

        async def then_changed(*args: Any) -> list[uuid.UUID]:
            found: list[uuid.UUID] = await read(*args)
            assert found == [post]
            if meanwhile == "deleted":
                await sql(e, "DELETE FROM posts WHERE id = :i", i=post)
            else:
                async with AsyncSession(e, expire_on_commit=False) as s:
                    await review().approve(s, ws, user, post, 1)
            return found

        monkeypatch.setattr(review(), "_repick_candidates", then_changed)
        assert await env.repick() == {"outcome": "repicked", "posts": 0}
        if meanwhile == "approved":
            assert (await post_row(env, post))["status"] == "approved"
            assert await variant(env, post) == before
            assert [ev["kind"] for ev in await events(env, post)] == ["approve"]

    async def test_fr_n2_repick_twice_changes_nothing_more(self, env: HoldEnv, rig: Rig) -> None:
        await owner_photo(env, rig)
        post = await crawled(env, rig)
        assert await env.repick() == {"outcome": "repicked", "posts": 1}
        assert len(await events(env, post)) == 1
        await self.untouched(env, post)
