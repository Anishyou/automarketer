import importlib
import io
import json
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from PIL import Image, ImageChops, ImageColor, ImageStat
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.testing import capture_logs

from app.providers.storage.keys import asset_key
from tests.conftest import Committed
from tests.helpers import (
    as_,
    client_for,
    job_row,
    make_app,
    make_worker,
    sql,
    two_half_photo,
)
from tests.integration.test_brand_profile import profile, seed
from tests.integration.test_brand_safety_gate import PUB, Net
from tests.integration.test_calendar import MARKER, Env, rows, scalar, strategy_body
from tests.integration.test_crawl_job import HOME, make_brand, other_workspace


def fake_mod() -> Any:
    return importlib.import_module("app.providers.text.fake")


def pg() -> Any:
    return importlib.import_module("app.services.post_generation")


def handler() -> Any:
    return importlib.import_module("app.workers.handlers.post_generation")


def posts_mod() -> Any:
    return importlib.import_module("app.domain.posts")


def canned_copy(platform: str = "instagram", **changes: Any) -> dict[str, Any]:
    m = pg().post_copy_model(platform)
    out: dict[str, Any] = json.loads(fake_mod().CANNED["PostCopy"](m))
    return {**out, **changes}


def flag_keys(variant: dict[str, Any]) -> list[str]:
    return [f"{f['level']}:{f['code']}" for f in variant["review_flags"]]


def png(colour: str) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), colour).save(buf, "PNG")
    return buf.getvalue()


class Rig:
    """Fake text, image and moderation providers behind one registry, and local storage."""

    def __init__(self, c: Committed, tmp_path: Path, *script: str) -> None:
        reg = importlib.import_module("app.providers.registry")
        self.text = fake_mod().FakeTextProvider(list(script))
        self.image = importlib.import_module("app.providers.image.fake").FakeImageProvider()
        self.mod = importlib.import_module("app.providers.moderation.fake").FakeModerationProvider()
        self.registry = reg.ProviderRegistry(
            c.engine,
            text_providers={"fake": self.text},
            default=reg.Route("fake", "fake"),
            image_providers={"fake": self.image},
            image_route=reg.Route("fake", "fake"),
            moderation=self.mod,
        )
        self.storage = importlib.import_module("app.providers.storage.local").LocalDiskStorage(
            tmp_path, signing_key=b"k" * 32
        )

    def calls(self) -> tuple[int, int, int]:
        return len(self.text.calls), len(self.image.calls), len(self.mod.calls)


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


async def add_slot(
    env: Env,
    platform: str = "instagram",
    fmt: str = "image",
    days: int = 3,
    workspace_id: uuid.UUID | None = None,
    brand_id: uuid.UUID | None = None,
) -> uuid.UUID:
    cal = importlib.import_module("app.domain.calendar")
    slot = cal.CalendarSlot(
        workspace_id=workspace_id or env.c.workspace_id,
        brand_id=brand_id or env.brand_id,
        platform=platform,
        starts_at=datetime.now(UTC).replace(hour=10, minute=0, second=0, microsecond=0)
        + timedelta(days=days),
        pillar="Menu hero",
        format=fmt,
        idea="Tonkotsu, 18 hours in the pot",
        why_now="First cold week",
        cites_kind="season",
        cites_label="winter",
    )
    async with AsyncSession(env.c.engine, expire_on_commit=False) as s:
        s.add(slot)
        await s.commit()
    return uuid.UUID(str(slot.id))


async def add_post(
    env: Env,
    slot_id: uuid.UUID,
    status: str = "needs_review",
    workspace_id: uuid.UUID | None = None,
    brand_id: uuid.UUID | None = None,
) -> uuid.UUID:
    post = posts_mod().Post(
        workspace_id=workspace_id or env.c.workspace_id,
        brand_id=brand_id or env.brand_id,
        slot_id=slot_id,
        status=status,
    )
    async with AsyncSession(env.c.engine, expire_on_commit=False) as s:
        s.add(post)
        await s.commit()
    return uuid.UUID(str(post.id))


async def add_asset(
    env: Env,
    rig: Rig,
    colour: str = "red",
    *,
    source: str = "uploaded",
    type: str = "image",  # noqa: A002
    parent_id: uuid.UUID | None = None,
    deleted: bool = False,
    data: bytes | None = None,
) -> tuple[uuid.UUID, bytes]:
    assets = importlib.import_module("app.domain.assets")
    keys = importlib.import_module("app.providers.storage.keys")
    now = datetime.now(UTC)
    data = png(colour) if data is None else data
    try:
        width, height = Image.open(io.BytesIO(data)).size
    except Exception:  # bytes that are no image, for the overlay's refusals
        width = height = 16
    extra: dict[str, Any] = {}
    if source == "crawled":
        extra["rights_confirmed_at"] = now
    if source == "generated":
        extra.update(prompt_used="p", provider="fake", model="fake")
    asset = assets.Asset(
        workspace_id=env.c.workspace_id,
        brand_id=env.brand_id,
        parent_id=parent_id,
        variant="original" if parent_id is None else "1:1",
        type=type,
        source=source,
        name="a",
        ext="png",
        size_bytes=len(data),
        width=width,
        height=height,
        deleted_at=now if deleted else None,
        **extra,
    )
    async with AsyncSession(env.c.engine, expire_on_commit=False) as s:
        s.add(asset)
        await s.commit()
    key = keys.asset_key(env.c.workspace_id, env.brand_id, asset.id, "png")
    await rig.storage.put(key, data)
    return uuid.UUID(str(asset.id)), data


async def post_slot(env: Env, slot_id: uuid.UUID, token: str | None = None) -> httpx.Response:
    return await env.client.post(
        f"/v1/calendar-slots/{slot_id}/generate", headers=as_(token or env.token)
    )


async def run_worker(env: Env, rig: Rig, net: Net | None = None) -> None:
    # Only the job under test may be claimable (lessons, 013).
    await sql(
        env.c.engine,
        "UPDATE jobs SET status = 'succeeded' WHERE type <> 'post_generation'"
        " AND status = 'queued'",
    )
    async with (net or Net()).client() as http:
        worker = make_worker(
            env.c.engine,
            handlers={
                "post_generation": partial(
                    handler().run, registry=rig.registry, storage=rig.storage, client=http
                )
            },
        )
        assert await worker.run_once() is True


async def go(
    env: Env, rig: Rig, slot_id: uuid.UUID, net: Net | None = None, ok: bool = True
) -> dict[str, Any]:
    r = await post_slot(env, slot_id)
    assert r.status_code == 202, r.text
    job_id = uuid.UUID(r.json()["job_id"])
    await run_worker(env, rig, net)
    row = await job_row(env.c.engine, job_id)
    if ok:
        assert row["status"] == "succeeded", row["error"]
    return row


async def variants(env: Env) -> list[dict[str, Any]]:
    return await rows(env.c.engine, "SELECT * FROM post_variants ORDER BY created_at, id")


async def post_count(env: Env) -> int:
    n: int = await scalar(env.c.engine, "SELECT count(*) FROM posts")
    return n


async def job_count(env: Env) -> int:
    n: int = await scalar(env.c.engine, "SELECT count(*) FROM jobs WHERE type = 'post_generation'")
    return n


async def base_of(env: Env, asset_id: uuid.UUID) -> uuid.UUID:
    """The photo an asset is a rendition or overlay composite of; the asset itself for a photo."""
    found: uuid.UUID = await scalar(
        env.c.engine, "SELECT coalesce(parent_id, id) FROM assets WHERE id = :i", i=asset_id
    )
    return found


async def stored(env: Env, rig: Rig, asset_id: uuid.UUID) -> bytes:
    """The bytes in storage under the asset's key."""
    (a,) = await rows(env.c.engine, "SELECT * FROM assets WHERE id = :i", i=asset_id)
    data: bytes = await rig.storage.get(
        asset_key(a["workspace_id"], a["brand_id"], a["id"], a["ext"])
    )
    return data


class TestFR_E1:
    async def test_fr_e1_1_post_queues_one_job_and_reuses_it(self, env: Env) -> None:
        await env.ready()
        slot = await add_slot(env)
        r = await post_slot(env, slot)
        assert r.status_code == 202, r.text
        b = r.json()
        assert set(b) == {"slot_id", "job_id"}
        assert b["slot_id"] == str(slot)
        row = await job_row(env.c.engine, uuid.UUID(b["job_id"]))
        assert row["type"] == "post_generation"
        assert row["max_attempts"] == 1
        assert row["payload"] == {"slot_id": str(slot)}
        assert (await post_slot(env, slot)).json()["job_id"] == b["job_id"]
        assert await job_count(env) == 1
        await sql(
            env.c.engine,
            "UPDATE jobs SET status = 'running', cancel_requested = true WHERE id = :i",
            i=uuid.UUID(b["job_id"]),
        )
        assert (await post_slot(env, slot)).json()["job_id"] != b["job_id"]
        assert await job_count(env) == 2

    async def test_fr_e1_2_post_exists_is_409(self, env: Env) -> None:
        await env.ready()
        slot = await add_slot(env)
        await add_post(env, slot)
        r = await post_slot(env, slot)
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "post_exists"
        assert await job_count(env) == 0

    async def test_fr_e1_2_no_saved_strategy_is_409(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        slot = await add_slot(env)
        r = await post_slot(env, slot)
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "strategy_not_saved"
        assert await job_count(env) == 0

    async def test_fr_e1_2_slot_deleted_after_authorize_is_404(self, env: Env) -> None:
        await env.ready()
        slot = await add_slot(env)
        await sql(env.c.engine, "DELETE FROM calendar_slots WHERE id = :i", i=slot)
        errors = importlib.import_module("app.core.errors")
        async with AsyncSession(env.c.engine) as s:
            with pytest.raises(errors.AppError) as caught:
                await pg().request(s, env.c.workspace_id, slot)
        assert (caught.value.code, caught.value.status) == ("calendar_slot_not_found", 404)
        assert await job_count(env) == 0

    async def test_fr_e1_2_no_profile_is_404(self, env: Env) -> None:
        await env.save_strategy()
        slot = await add_slot(env)
        r = await post_slot(env, slot)
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "profile_not_found"
        assert await job_count(env) == 0

    async def test_fr_e1_2_foreign_unknown_and_malformed_slots_are_404(self, env: Env) -> None:
        await env.ready()
        async with other_workspace(env.c) as ws:
            brand = await make_brand(env.c.engine, ws, HOME)
            foreign = await add_slot(env, workspace_id=ws, brand_id=brand)
            for ident in (foreign, uuid.uuid4(), "not-a-uuid"):
                r = await env.client.post(
                    f"/v1/calendar-slots/{ident}/generate", headers=as_(env.token)
                )
                assert r.status_code == 404
                assert r.json()["error"]["code"] == "calendar_slot_not_found"
        assert await job_count(env) == 0

    async def test_fr_e1_2_viewer_gets_403(self, env: Env) -> None:
        await env.ready()
        slot = await add_slot(env)
        r = await post_slot(env, slot, await env.c.sign_in("viewer"))
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "forbidden"
        assert await job_count(env) == 0

    async def test_fr_c3_a_real_photo_brings_its_own_alt_text(self, env: Env, rig: Rig) -> None:
        await env.ready()
        photo, _ = await add_asset(env, rig)
        await sql(env.c.engine, "UPDATE assets SET alt_text = 'Our counter' WHERE id = :i", i=photo)
        await go(env, rig, await add_slot(env))
        (v,) = await variants(env)
        assert (v["visual_source"], v["alt_text"]) == ("uploaded", "Our counter")

    async def test_fr_e1_3_job_writes_one_needs_review_instagram_post(
        self, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        slot = await add_slot(env)
        row = await go(env, rig, slot)
        (post,) = await rows(env.c.engine, "SELECT * FROM posts")
        assert post["status"] == "needs_review"
        assert post["job_id"] == row["id"]
        assert post["slot_id"] == slot
        assert row["result"] == {"outcome": "generated", "post_id": str(post["id"])}
        (v,) = await variants(env)
        assert v["post_id"] == post["id"]
        assert v["platform"] == "instagram"
        assert v["language"] == "en"
        assert v["alt_text"]
        assert v["first_comment"]
        assert v["link"] is None
        assert v["visual_reason"]
        assert 3 <= len(v["hashtags"]) <= 5
        assert v["hashtags"][:2] == ["norikitchen", "handrolls"]
        assert not any(t.startswith("#") for t in v["hashtags"])

    @pytest.mark.parametrize(
        ("platform", "link", "comment", "tags"),
        [("facebook", HOME, False, True), ("gbp", HOME, False, False)],
    )
    async def test_fr_e1_4_link_comment_and_hashtags_follow_the_platform(
        self, platform: str, link: str, comment: bool, tags: bool, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        await go(env, rig, await add_slot(env, platform))
        (v,) = await variants(env)
        assert v["platform"] == platform
        assert v["link"] == link
        assert v["first_comment"] is None
        assert (len(v["hashtags"]) >= 5) is tags
        if not tags:
            assert v["hashtags"] == []

    @pytest.mark.parametrize("platform", ["instagram", "facebook", "gbp", "linkedin"])
    async def test_fr_e1_4_manual_brand_has_no_link_on_any_platform(
        self, platform: str, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        await sql(
            env.c.engine, "UPDATE brands SET website_url = NULL WHERE id = :i", i=env.brand_id
        )
        await go(env, rig, await add_slot(env, platform))
        (v,) = await variants(env)
        assert v["link"] is None

    async def test_fr_e1_6_prompt_holds_the_inputs_and_no_evidence(
        self, env: Env, rig: Rig
    ) -> None:
        data = profile()
        data["name"]["evidence"] = {"url": HOME, "snippet": MARKER}
        await seed(env.c, env.brand_id, data)
        await env.save_strategy()
        await go(env, rig, await add_slot(env))
        (call,) = [c for c in rig.text.calls if c["output"] == "PostCopy"]
        prompt = call["prompt"]
        guide = importlib.import_module("app.services.strategy.verticals").guide_for("restaurant")
        angles = json.loads(fake_mod().CANNED["ContentPillars"])["pillars"][0]["angles"]
        for needle in (
            "Nori Kitchen",
            "warm",
            "#norikitchen",
            guide.must[0],
            guide.avoid[0],
            "Menu hero",
            angles[0],
            "Tonkotsu, 18 hours in the pot",
            "First cold week",
            "instagram",
            strategy_body()["objective"],
        ):
            assert needle in prompt, needle
        data = json.loads(prompt.removeprefix(pg().POST_PROMPT_HEADER))
        assert data["language"] == strategy_body()["languages"][0]
        assert MARKER not in prompt
        assert "confidence" not in prompt
        assert call["system"] == pg().POST_SYSTEM
        assert "data" in pg().POST_SYSTEM.lower()

    async def test_fr_e1_7_second_run_makes_no_calls_and_keeps_one_post(
        self, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        slot = await add_slot(env)
        row = await go(env, rig, slot)
        before = rig.calls()
        assert before[0] >= 1
        await sql(
            env.c.engine,
            "UPDATE jobs SET status = 'queued', run_after = now() WHERE id = :i",
            i=row["id"],
        )
        await run_worker(env, rig)
        assert rig.calls() == before
        assert await post_count(env) == 1
        again = await job_row(env.c.engine, row["id"])
        assert again["status"] == "succeeded"
        assert again["result"]["outcome"] in ("exists", "generated")

    async def test_fr_e1_7_post_written_during_the_text_call_gives_exists(
        self, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        slot = await add_slot(env)
        mid: list[uuid.UUID] = []
        complete_json = rig.text.complete_json

        async def write_then_complete(**kw: Any) -> Any:
            if not mid:
                mid.append(await add_post(env, slot))
            return await complete_json(**kw)

        rig.text.complete_json = write_then_complete
        row = await go(env, rig, slot)
        assert row["result"] == {"outcome": "exists", "post_id": str(mid[0])}
        assert await post_count(env) == 1
        assert await variants(env) == []

    async def test_fr_e1_7_slot_deleted_during_the_text_call_gives_skipped(
        self, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        slot = await add_slot(env)
        complete_json = rig.text.complete_json

        async def delete_then_complete(**kw: Any) -> Any:
            await sql(env.c.engine, "DELETE FROM calendar_slots WHERE id = :i", i=slot)
            return await complete_json(**kw)

        rig.text.complete_json = delete_then_complete
        row = await go(env, rig, slot)
        assert row["result"] == {"outcome": "skipped"}
        assert await post_count(env) == 0

    async def test_fr_e1_14_gate_runs_on_the_copy_and_the_real_photo(
        self, env: Env, rig: Rig
    ) -> None:
        await seed(
            env.c,
            env.brand_id,
            profile(industry={"vertical": "nightlife", "speciality": "Cocktail bar"}),
        )
        await env.save_strategy()
        await add_asset(env, rig, "blue", source="owner")
        await go(env, rig, await add_slot(env), net=Net())
        (v,) = await variants(env)
        assert "block:alcohol_age_wording" in flag_keys(v)
        # The gate moderates the image the post carries: the photo, or its composite (FR-E4).
        carried = await stored(env, rig, v["asset_id"])
        assert any(c["image"] == carried for c in rig.mod.calls)

    async def test_fr_e1_15_get_post_returns_the_post_out_shape(self, env: Env, rig: Rig) -> None:
        await env.ready()
        slot = await add_slot(env)
        row = await go(env, rig, slot)
        post_id = row["result"]["post_id"]
        r = await env.client.get(f"/v1/posts/{post_id}", headers=as_(env.token))
        assert r.status_code == 200, r.text
        b = r.json()
        assert set(b) == {
            "id",
            "comments",
            "auto_approve_at",
            "brand_id",
            "slot_id",
            "job_id",
            "status",
            "starts_at",
            "pillar",
            "created_at",
            "variants",
            "version",
            "pending_job_id",
            "idea",
            "why_now",
        }
        assert (b["id"], b["brand_id"], b["slot_id"]) == (post_id, str(env.brand_id), str(slot))
        assert (b["version"], b["pending_job_id"]) == (1, None)
        assert (b["idea"], b["why_now"]) == ("Tonkotsu, 18 hours in the pot", "First cold week")
        assert b["job_id"] == str(row["id"])
        assert b["status"] == "needs_review"
        assert b["pillar"] == "Menu hero"
        (slot_row,) = await rows(
            env.c.engine, "SELECT starts_at FROM calendar_slots WHERE id = :i", i=slot
        )
        assert datetime.fromisoformat(b["starts_at"]) == slot_row["starts_at"]
        (v,) = b["variants"]
        assert set(v) == {
            "id",
            "platform",
            "text",
            "hashtags",
            "caption",
            "alt_text",
            "first_comment",
            "link",
            "language",
            "visual_source",
            "asset_id",
            "slide_ids",
            "ai_generated",
            "visual_reason",
            "review_flags",
            "video",
            "poster_asset_id",
        }
        assert v["caption"] == pg().compose(v["platform"], v["text"], v["hashtags"])
        assert v["ai_generated"] is True
        assert v["visual_source"] == "generated"
        for f in v["review_flags"]:
            assert set(f) >= {"level", "code", "message"}

    async def test_fr_e1_15_foreign_unknown_and_malformed_posts_are_404(self, env: Env) -> None:
        async with other_workspace(env.c) as ws:
            brand = await make_brand(env.c.engine, ws, HOME)
            slot = await add_slot(env, workspace_id=ws, brand_id=brand)
            foreign = await add_post(env, slot, workspace_id=ws, brand_id=brand)
            for ident in (foreign, uuid.uuid4(), "not-a-uuid"):
                r = await env.client.get(f"/v1/posts/{ident}", headers=as_(env.token))
                assert r.status_code == 404
                assert r.json()["error"]["code"] == "post_not_found"

    async def test_fr_e1_16_list_filters_and_pages(self, env: Env) -> None:
        ids: list[uuid.UUID] = []
        for status in ("needs_review", "approved", "needs_review"):
            ids.append(await add_post(env, await add_slot(env, days=len(ids) + 1), status))
        base = f"/v1/brands/{env.brand_id}/posts"

        async def get(query: str = "") -> Any:
            r = await env.client.get(base + query, headers=as_(env.token))
            assert r.status_code == 200, r.text
            return r.json()

        body = await get()
        assert set(body) == {"items", "next_cursor"}
        assert [i["id"] for i in body["items"]] == [str(i) for i in reversed(ids)]
        assert body["next_cursor"] is None
        assert all(i["variants"] == [] for i in body["items"])
        assert [i["id"] for i in (await get("?status=needs_review"))["items"]] == [
            str(ids[2]),
            str(ids[0]),
        ]
        first = await get("?limit=1")
        assert [i["id"] for i in first["items"]] == [str(ids[2])]
        assert first["next_cursor"]
        second = await get(f"?limit=1&cursor={first['next_cursor']}")
        assert [i["id"] for i in second["items"]] == [str(ids[1])]
        assert [i["id"] for i in (await get("?cursor="))["items"]] == [str(i) for i in ids[::-1]]
        r = await env.client.get(base + "?status=bogus", headers=as_(env.token))
        assert r.status_code == 422

    async def test_fr_e1_20_checks_and_unique_slot(self, env: Env) -> None:
        slot = await add_slot(env)
        post = await add_post(env, slot)
        with pytest.raises(IntegrityError):
            await add_post(env, slot)
        with pytest.raises(IntegrityError):
            await add_post(env, await add_slot(env, days=4), status="bogus")

        async def variant(source: str) -> None:
            async with AsyncSession(env.c.engine) as s:
                s.add(
                    posts_mod().PostVariant(
                        workspace_id=env.c.workspace_id,
                        post_id=post,
                        platform="instagram",
                        text="t",
                        hashtags=[],
                        alt_text="a",
                        first_comment=None,
                        link=None,
                        language="en",
                        visual_source=source,
                        asset_id=None,
                        ai_generated=False,
                        visual_reason="r",
                        review_flags=[],
                    )
                )
                await s.commit()

        await variant("none")
        with pytest.raises(IntegrityError):
            await variant("bogus")
        with pytest.raises(IntegrityError):
            await sql(env.c.engine, "UPDATE workspaces SET ai_images = 'bogus'")


class TestFR_E2:
    async def test_fr_e2_11_no_real_photo_makes_an_ai_image(self, env: Env, rig: Rig) -> None:
        await env.ready()
        await go(env, rig, await add_slot(env))
        (v,) = await variants(env)
        assert v["visual_source"] == "generated"
        assert v["ai_generated"] is True
        (asset,) = await rows(env.c.engine, "SELECT * FROM assets WHERE id = :i", i=v["asset_id"])
        assert asset["source"] == "generated"
        guide = importlib.import_module("app.services.strategy.verticals").guide_for("restaurant")
        assert canned_copy()["image_subject"] in asset["prompt_used"]
        for item in guide.must:
            assert item in asset["prompt_used"]
        (call,) = rig.image.calls
        assert call["aspect"] == "4:5"
        assert "warn:ai_media_label" in flag_keys(v)

    async def test_fr_e2_13_every_reason_is_set_and_a_carousel_says_one_image(
        self, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        await go(env, rig, await add_slot(env, "instagram", "image", days=3))
        await go(env, rig, await add_slot(env, "instagram", "carousel", days=4))
        got = await variants(env)
        assert len(got) == 2
        assert all(v["visual_reason"].strip() for v in got)
        assert "one image" in got[1]["visual_reason"].lower()


class TestFR_N2:
    async def test_fr_n2_10_non_candidates_are_never_picked(self, env: Env, rig: Rig) -> None:
        await env.ready()
        await sql(env.c.engine, "UPDATE workspaces SET ai_images = 'never'")
        original, _ = await add_asset(env, rig, "green", source="uploaded")
        await add_asset(env, rig, "red", source="uploaded", type="logo")
        await add_asset(env, rig, "red", source="owner", deleted=True)
        await add_asset(env, rig, "red", source="uploaded", type="video")
        await add_asset(env, rig, "red", source="generated")
        await add_asset(env, rig, "red", source="uploaded", parent_id=original)
        await sql(
            env.c.engine,
            "UPDATE assets SET deleted_at = now() WHERE id = :i",
            i=original,
        )
        await go(env, rig, await add_slot(env))
        (v,) = await variants(env)
        assert v["visual_source"] == "none"
        assert v["asset_id"] is None

    async def test_fr_n2_10_owner_then_uploaded_then_crawled(self, env: Env, rig: Rig) -> None:
        await env.ready()
        crawled, _ = await add_asset(env, rig, "red", source="crawled")
        uploaded, _ = await add_asset(env, rig, "green", source="uploaded")
        owner, _ = await add_asset(env, rig, "blue", source="owner")
        picked = []
        for i, gone in enumerate((owner, uploaded, None)):
            await go(env, rig, await add_slot(env, days=3 + i))
            picked.append(await base_of(env, (await variants(env))[-1]["asset_id"]))
            if gone:
                await sql(
                    env.c.engine, "UPDATE assets SET deleted_at = now() WHERE id = :i", i=gone
                )
        assert picked == [owner, uploaded, crawled]

    async def test_fr_n2_10_inside_a_tier_the_least_used_then_newest_wins(
        self, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        older, _ = await add_asset(env, rig, "red", source="uploaded")
        newer, _ = await add_asset(env, rig, "green", source="uploaded")
        picked = []
        for i in range(3):
            await go(env, rig, await add_slot(env, days=3 + i))
            picked.append(await base_of(env, (await variants(env))[-1]["asset_id"]))
        assert picked == [newer, older, newer]

    async def test_fr_n2_12_never_without_a_photo_gives_none_and_a_block(
        self, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        await sql(env.c.engine, "UPDATE workspaces SET ai_images = 'never'")
        await go(env, rig, await add_slot(env))
        (v,) = await variants(env)
        assert v["visual_source"] == "none"
        assert v["asset_id"] is None
        assert v["ai_generated"] is False
        assert "block:no_visual" in flag_keys(v)
        assert rig.image.calls == []
        assert await scalar(env.c.engine, "SELECT count(*) FROM assets") == 0

    async def test_fr_n2_12_allowed_swaps_a_photo_only_when_not_about_the_real_thing(
        self, env: Env, tmp_path: Path, committed: Committed
    ) -> None:
        await env.ready()
        await sql(env.c.engine, "UPDATE workspaces SET ai_images = 'allowed'")
        generic = json.dumps(canned_copy(shows_real=False))
        rig = Rig(committed, tmp_path, generic)
        owner, _ = await add_asset(env, rig, "blue", source="owner")
        await go(env, rig, await add_slot(env, days=3))
        first = (await variants(env))[-1]
        assert first["visual_source"] == "generated"
        assert await base_of(env, first["asset_id"]) != owner
        await go(env, rig, await add_slot(env, days=4))  # canned copy: shows_real is true
        second = (await variants(env))[-1]
        assert await base_of(env, second["asset_id"]) == owner
        assert second["ai_generated"] is False


# FR-I7: the generated caption must fit once its links are shortened.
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
    async def test_fr_i7_6_draft_counts_links_at_their_shortened_length(
        self, committed: Committed, tmp_path: Path, env: Env, link_origin: None
    ) -> None:
        await seed(env.c, env.brand_id, profile(hashtags=[]))  # only the copy's hashtags
        await env.save_strategy()
        rule = pg().PLATFORM_RULES["instagram"]
        body = "http://a.co " + "b" * (pg().body_cap(rule) - len("http://a.co "))
        hook, cta = "H" * pg().HOOK_MAX, "C" * pg().CTA_MAX
        tags = [c * pg().TAG_MAX for c in "abcde"]
        copy = canned_copy("instagram", hook=hook, body=body, cta=cta, hashtags=tags)
        # The worst case fits as written, so only the shortened length can refuse it.
        caption = pg().compose("instagram", f"{hook}\n\n{body}\n\n{cta}", tags)
        assert len(caption) == rule.limit == 2200
        rig = Rig(committed, tmp_path, json.dumps(copy))
        slot = await add_slot(env)
        net = Net(hosts={"a.co": [PUB]})  # the gate may check the link
        row = await go(env, rig, slot, net, ok=False)
        assert row["status"] in ("failed", "dead")
        assert row["error"]["code"] == "provider_invalid_output"
        assert await variants(env) == []


# FR-E4: the overlay step. Instagram's safe box is (68, 68, 1012, 1282), pad 22, bar 13.
BAND = "#1A73E8"
HOOK = "Eighteen hours in the pot."
MARGIN = 68
BOTTOM = 1282
THIN_BAR = 13
# The columns a composite copies from its base unchanged (the first three are ids and scope).
COPIED = (
    "workspace_id",
    "brand_id",
    "type",
    "source",
    "name",
    "origin_url",
    "created_by",
    "rights_confirmed_at",
    "rights_confirmed_by",
    "prompt_used",
    "provider",
    "model",
    "seed",
    "alt_text",
)


def overlay_mod() -> Any:
    return importlib.import_module("app.services.overlay")


def step_exists() -> None:
    """A test that expects no composite must not pass just because there is no overlay step."""
    assert "instagram" in pg().OVERLAY_PLACEMENTS


def hook_off_rig(committed: Committed, tmp_path: Path) -> Rig:
    """Copy whose hook stays off the image. Without the field the copy is refused and retried."""
    assert "hook_on_image" in pg().post_copy_model("instagram").model_fields
    return Rig(committed, tmp_path, json.dumps(canned_copy(hook_on_image=False)))


def decode(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data)).convert("RGB")


def expected(
    data: bytes,
    *,
    placement: str = "instagram_feed",
    template: str = "band",
    headline: str | None = HOOK,
    colour: str | None = BAND,
    focal: tuple[float, float] | None = None,
) -> Image.Image:
    ov = overlay_mod()
    spec = ov.OverlaySpec(
        image=data,
        placement=placement,
        template=template,
        headline=headline,
        colour=colour,
        focal=focal,
    )
    out: Image.Image = ov.compose(spec)
    return out


def block_diff(a: Image.Image, b: Image.Image, x: int, y: int) -> float:
    """The mean absolute channel difference over the 16x16 block at (x, y)."""
    box = (x, y, x + 16, y + 16)
    return sum(ImageStat.Stat(ImageChops.difference(a.crop(box), b.crop(box))).mean) / 3


def mean_diff(a: Image.Image, b: Image.Image) -> float:
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3


def margin_blocks(size: tuple[int, int]) -> list[tuple[int, int]]:
    """Block origins on a 64 px grid (and the far edges) wholly inside the four 68 px margins."""
    w, h = size
    xs = sorted({*range(0, w - 15, 64), w - 16})
    ys = sorted({*range(0, h - 15, 64), h - 16})
    return [
        (x, y)
        for x in xs
        for y in ys
        if x + 16 <= MARGIN or x >= w - MARGIN or y + 16 <= MARGIN or y >= h - MARGIN
    ]


def worst_margin(a: Image.Image, b: Image.Image) -> float:
    blocks = margin_blocks(a.size)
    assert len(blocks) > 30
    return max(block_diff(a, b, x, y) for x, y in blocks)


def rgb(colour: str) -> tuple[int, int, int]:
    return cast_rgb(ImageColor.getrgb(colour))


def cast_rgb(value: Any) -> tuple[int, int, int]:
    r, g, b = value[:3]
    return int(r), int(g), int(b)


def px(im: Image.Image, xy: tuple[int, int]) -> tuple[int, ...]:
    return cast(tuple[int, ...], im.getpixel(xy))


def near(pixel: Any, want: tuple[int, int, int], tol: int) -> bool:
    return all(abs(p - q) <= tol for p, q in zip(pixel[:3], want, strict=True))


def count_near(
    im: Image.Image, want: tuple[int, int, int], tol: int, box: tuple[int, int, int, int]
) -> int:
    """The pixels of `box` within `tol` of `want` in every channel."""
    mask: Image.Image | None = None
    for channel, target in zip(im.crop(box).split(), want, strict=True):
        hit = channel.point([255 if abs(v - target) <= tol else 0 for v in range(256)])
        mask = hit if mask is None else ImageChops.darker(mask, hit)
    assert mask is not None
    return int(mask.histogram()[255])


async def asset_row(env: Env, asset_id: uuid.UUID) -> dict[str, Any]:
    (row,) = await rows(env.c.engine, "SELECT * FROM assets WHERE id = :i", i=asset_id)
    return row


async def overlays(env: Env, base: uuid.UUID | None = None, *, live: bool = False) -> list[Any]:
    """The overlay composites, oldest first; of one base, and only the live ones, on request."""
    return await rows(
        env.c.engine,
        "SELECT * FROM assets WHERE variant = 'overlay'"
        " AND (CAST(:b AS uuid) IS NULL OR parent_id = :b)"
        " AND (NOT :live OR deleted_at IS NULL) ORDER BY created_at, id",
        b=base,
        live=live,
    )


async def owner_photo(
    env: Env,
    rig: Rig,
    *,
    focal: tuple[float, float] | None = None,
    left: str = "#20C040",
    right: str = "#F0E020",
) -> tuple[uuid.UUID, bytes]:
    asset_id, data = await add_asset(
        env, rig, source="owner", data=two_half_photo(left=left, right=right)
    )
    if focal is not None:
        await sql(
            env.c.engine,
            "UPDATE assets SET focal_x = :x, focal_y = :y WHERE id = :i",
            x=focal[0],
            y=focal[1],
            i=asset_id,
        )
    return asset_id, data


async def composite(env: Env, rig: Rig) -> tuple[dict[str, Any], dict[str, Any], bytes]:
    """The only variant, its overlay composite row and the composite's stored bytes."""
    (v,) = await variants(env)
    assert v["asset_id"] is not None
    comp = await asset_row(env, v["asset_id"])
    assert comp["variant"] == "overlay", comp["variant"]
    return v, comp, await stored(env, rig, comp["id"])


async def approve(env: Env, post_id: Any, version: int = 1) -> httpx.Response:
    return await env.client.post(
        f"/v1/posts/{post_id}/approve", json={"base_version": version}, headers=as_(env.token)
    )


def post_of(row: dict[str, Any]) -> str:
    return str(row["result"]["post_id"])


def raise_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """The first check_variant raises; later ones run."""
    original = pg().check_variant
    calls: list[int] = []

    async def flaky(*a: Any, **kw: Any) -> Any:
        if not calls:
            calls.append(1)
            raise RuntimeError("check_variant failed")
        return await original(*a, **kw)

    monkeypatch.setattr(pg(), "check_variant", flaky)


def before_check(monkeypatch: pytest.MonkeyPatch, action: Any) -> list[int]:
    """Runs `await action()` once, from inside the first check_variant: the composite exists."""
    fired: list[int] = []
    original = pg().check_variant

    async def wrapped(*a: Any, **kw: Any) -> Any:
        if not fired:
            fired.append(1)
            await action()
        return await original(*a, **kw)

    monkeypatch.setattr(pg(), "check_variant", wrapped)
    return fired


async def brand_bar_on(env: Env) -> None:
    await sql(env.c.engine, "UPDATE brands SET brand_bar = true WHERE id = :i", i=env.brand_id)


class TestFR_E4:
    async def test_fr_e4_1_owner_photo_gets_a_branded_composite(self, env: Env, rig: Rig) -> None:
        await env.ready()
        await brand_bar_on(env)
        photo, data = await owner_photo(env, rig)
        await go(env, rig, await add_slot(env))
        v, comp, out = await composite(env, rig)
        assert comp["parent_id"] == photo
        assert (comp["ext"], comp["width"], comp["height"]) == ("jpg", 1080, 1350)
        assert comp["size_bytes"] == len(out)
        assert comp["deleted_at"] is None
        assert (comp["source"], v["visual_source"], v["ai_generated"]) == ("owner", "owner", False)
        base = await asset_row(env, photo)
        for col in COPIED:
            assert comp[col] == base[col], col
        assert comp["colours"] == [] and comp["tags"] == []
        assert comp["focal_x"] is None and comp["focal_y"] is None
        want, got = expected(data), decode(out)
        assert got.size == (1080, 1350)
        assert worst_margin(got, want) <= 6
        assert mean_diff(got, want) <= 4
        for y in (1275, BOTTOM - THIN_BAR - 10):  # the band is taller than the thin bar
            assert near(got.getpixel((79, y)), rgb(BAND), 12), y
        ink = rgb(overlay_mod().ink(BAND))
        assert count_near(got, ink, 40, (90, 1082, 990, 1282)) >= 200

    async def test_fr_e4_1_the_base_focal_point_steers_the_crop(self, env: Env, rig: Rig) -> None:
        await env.ready()
        await brand_bar_on(env)
        focal = (0.2, 0.5)
        _, data = await owner_photo(env, rig, focal=focal)
        await go(env, rig, await add_slot(env))
        _, _, out = await composite(env, rig)
        assert worst_margin(decode(out), expected(data, focal=focal)) <= 6
        # The photo's halves differ, so the unfocused crop must tell the test apart.
        assert worst_margin(expected(data), expected(data, focal=focal)) > 6

    async def test_fr_e4_2_generated_image_keeps_its_provenance(self, env: Env, rig: Rig) -> None:
        await env.ready()
        await go(env, rig, await add_slot(env))
        v, comp, _ = await composite(env, rig)
        base = await asset_row(env, comp["parent_id"])
        assert (base["variant"], base["source"]) == ("original", "generated")
        assert (comp["source"], v["visual_source"], v["ai_generated"]) == (
            "generated",
            "generated",
            True,
        )
        for col in COPIED:
            assert comp[col] == base[col], col
        assert comp["prompt_used"] and comp["provider"] and comp["model"]

    @pytest.mark.parametrize(
        ("platform", "size"),
        [("instagram", (1080, 1350)), ("facebook", (1080, 1080)), ("gbp", (1200, 1200))],
    )
    async def test_fr_e4_3_composite_has_the_platform_aspect(
        self, platform: str, size: tuple[int, int], env: Env, rig: Rig
    ) -> None:
        await env.ready()
        photo, _ = await owner_photo(env, rig)
        await go(env, rig, await add_slot(env, platform))
        _, comp, out = await composite(env, rig)
        assert comp["parent_id"] == photo
        assert (comp["width"], comp["height"]) == size
        assert decode(out).size == size

    async def test_fr_e4_3_linkedin_gets_no_overlay(self, env: Env, rig: Rig) -> None:
        await env.ready()
        photo, _ = await owner_photo(env, rig)
        await go(env, rig, await add_slot(env, "linkedin"))
        step_exists()
        assert "linkedin" not in pg().OVERLAY_PLACEMENTS
        (v,) = await variants(env)
        assert v["asset_id"] == photo
        assert await overlays(env) == []

    async def test_fr_e4_3_video_draft_keeps_the_plain_photo(self, env: Env, rig: Rig) -> None:
        await env.ready()
        photos = [(await owner_photo(env, rig))[0] for _ in range(3)]
        await go(env, rig, await add_slot(env, "instagram", "video"))
        (v,) = await variants(env)
        assert (await rows(env.c.engine, "SELECT status FROM posts"))[0]["status"] == "generating"
        step_exists()
        assert v["asset_id"] in photos
        assert (await asset_row(env, v["asset_id"]))["variant"] == "original"
        assert await overlays(env) == []

    async def test_fr_e4_3_no_visual_makes_no_overlay(self, env: Env, rig: Rig) -> None:
        await env.ready()
        await sql(env.c.engine, "UPDATE workspaces SET ai_images = 'never'")
        await go(env, rig, await add_slot(env))
        step_exists()
        (v,) = await variants(env)
        assert v["asset_id"] is None
        assert await overlays(env) == []

    async def test_fr_e4_4_colour_without_a_headline_is_the_thin_bar(
        self, env: Env, committed: Committed, tmp_path: Path
    ) -> None:
        await env.ready()
        await brand_bar_on(env)
        rig = hook_off_rig(committed, tmp_path)
        _, data = await owner_photo(env, rig)
        await go(env, rig, await add_slot(env))
        _, _, out = await composite(env, rig)
        got, want = decode(out), expected(data, headline=None)
        assert near(got.getpixel((79, 1275)), rgb(BAND), 12)
        y = BOTTOM - THIN_BAR - 10
        assert not near(got.getpixel((79, y)), rgb(BAND), 12)  # above the bar: the photo
        assert block_diff(got, want, 79 - 8, y - 8) <= 6  # the block around the pixel
        assert worst_margin(got, want) <= 6
        assert mean_diff(got, want) <= 4
        ink = rgb(overlay_mod().ink(BAND))
        assert count_near(got, ink, 40, (68, 68, 1012, 1282)) == 0

    async def test_fr_e4_4_headline_without_a_colour_is_the_caption(
        self, env: Env, rig: Rig
    ) -> None:
        await seed(env.c, env.brand_id, profile(colours=[]))
        await env.save_strategy()
        _, data = await owner_photo(env, rig)
        await go(env, rig, await add_slot(env))
        _, _, out = await composite(env, rig)
        got = decode(out)
        want = expected(data, template="caption", colour=None)
        assert worst_margin(got, want) <= 6
        assert mean_diff(got, want) <= 4
        plain = expected(data, headline=None)  # its thin bar is at the bottom: the top is the crop
        for channel, base in zip(px(got, (540, 73)), px(plain, (540, 73)), strict=True):
            assert channel <= 0.45 * base + 12  # under the translucent backing

    async def test_fr_e4_4_no_colour_and_no_headline_makes_no_overlay(
        self, env: Env, committed: Committed, tmp_path: Path
    ) -> None:
        await seed(env.c, env.brand_id, profile(colours=[]))
        await env.save_strategy()
        rig = hook_off_rig(committed, tmp_path)
        photo, _ = await owner_photo(env, rig)
        await go(env, rig, await add_slot(env))
        (v,) = await variants(env)
        assert v["asset_id"] == photo
        assert await overlays(env) == []

    async def test_fr_e4_brand_bar_is_off_by_default_so_a_colour_gives_no_band(
        self, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        (brand,) = await rows(
            env.c.engine, "SELECT brand_bar FROM brands WHERE id = :i", i=env.brand_id
        )
        assert brand["brand_bar"] is False
        _, data = await owner_photo(env, rig)
        await go(env, rig, await add_slot(env))
        _, _, out = await composite(env, rig)
        got = decode(out)
        want = expected(data, template="caption", colour=None)
        assert worst_margin(got, want) <= 6
        assert mean_diff(got, want) <= 4
        for y in (1275, BOTTOM - THIN_BAR - 10):
            assert not near(got.getpixel((79, y)), rgb(BAND), 12), y
        assert count_near(got, rgb(BAND), 12, (68, 68, 1012, 1282)) == 0

    async def test_fr_e4_brand_bar_off_and_no_headline_keeps_the_plain_photo(
        self, env: Env, committed: Committed, tmp_path: Path
    ) -> None:
        await env.ready()
        rig = hook_off_rig(committed, tmp_path)
        photo, _ = await owner_photo(env, rig)
        await go(env, rig, await add_slot(env))
        step_exists()
        (v,) = await variants(env)
        assert v["asset_id"] == photo
        assert await overlays(env) == []

    async def test_fr_e4_5_the_gate_moderates_the_composite(self, env: Env, rig: Rig) -> None:
        await env.ready()
        _, data = await owner_photo(env, rig)
        await go(env, rig, await add_slot(env))
        _, _, out = await composite(env, rig)
        assert rig.mod.calls[-1]["image"] == out
        assert out != data

    @pytest.mark.parametrize(
        ("code", "bad"),
        [
            ("unsupported_media_type", b"this is plain text, not an image"),
            ("invalid_image", b"\x89PNG\r\n\x1a\n" + b"garbage" * 20),
        ],
    )
    async def test_fr_e4_6_unreadable_bytes_keep_the_plain_photo(
        self, code: str, bad: bytes, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        photo, _ = await add_asset(env, rig, source="owner", data=bad)
        with capture_logs() as logs:
            await go(env, rig, await add_slot(env))
        (v,) = await variants(env)
        assert v["asset_id"] == photo
        assert await overlays(env) == []
        assert (await rows(env.c.engine, "SELECT status FROM posts"))[0]["status"] == "needs_review"
        (skipped,) = [e for e in logs if e["event"] == "overlay_skipped"]
        assert (skipped["log_level"], skipped["code"]) == ("warning", code)
        assert HOOK not in json.dumps(logs, default=str)

    async def test_fr_e4_7_deleting_and_restoring_the_photo_follows_the_composite(
        self, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        photo, _ = await owner_photo(env, rig)
        post = post_of(await go(env, rig, await add_slot(env)))
        _, comp, _ = await composite(env, rig)
        h = as_(env.token)
        assert (await env.client.delete(f"/v1/assets/{photo}", headers=h)).status_code == 204
        assert (await asset_row(env, comp["id"]))["deleted_at"] is not None
        r = await approve(env, post)
        assert (r.status_code, r.json()["error"]["code"]) == (409, "post_blocked")
        assert r.json()["error"]["details"] == {"flags": ["block:no_visual"]}
        assert (await env.client.post(f"/v1/assets/{photo}/restore", headers=h)).status_code == 200
        assert (await asset_row(env, comp["id"]))["deleted_at"] is None
        assert (await approve(env, post)).status_code == 200

    async def test_fr_e4_8_a_base_deleted_during_the_draft_keeps_the_plain_photo(
        self, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        photo, _ = await owner_photo(env, rig)
        complete_json = rig.text.complete_json
        done: list[int] = []

        async def delete_then_complete(**kw: Any) -> Any:
            if not done:
                done.append(1)
                await sql(
                    env.c.engine, "UPDATE assets SET deleted_at = now() WHERE id = :i", i=photo
                )
            return await complete_json(**kw)

        rig.text.complete_json = delete_then_complete
        post = post_of(await go(env, rig, await add_slot(env)))
        assert done
        step_exists()
        (v,) = await variants(env)
        assert v["asset_id"] == photo
        assert await overlays(env, photo, live=True) == []
        r = await approve(env, post)
        assert (r.status_code, r.json()["error"]["code"]) == (409, "post_blocked")
        assert r.json()["error"]["details"] == {"flags": ["block:no_visual"]}

    async def test_fr_e4_9_a_failed_check_leaves_no_orphan_and_a_rerun_one_composite(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await env.ready()
        photo, _ = await owner_photo(env, rig)
        slot = await add_slot(env)
        raise_once(monkeypatch)
        await go(env, rig, slot, ok=False)
        (first,) = await overlays(env, photo)
        assert first["deleted_at"] is not None
        assert (await asset_row(env, photo))["deleted_at"] is None
        assert await post_count(env) == 0
        await go(env, rig, slot)
        (v,) = await variants(env)
        (live,) = await overlays(env, photo, live=True)
        assert v["asset_id"] == live["id"] != first["id"]

    async def test_fr_e4_9_a_cancel_after_the_composite_leaves_no_orphan(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await env.ready()
        photo, _ = await owner_photo(env, rig)
        slot = await add_slot(env)
        original = pg().check_variant
        fired: list[int] = []

        async def cancelling(*a: Any, **kw: Any) -> Any:
            out = await original(*a, **kw)
            if not fired:  # the composite is stored: the next cancel check ends the job
                fired.append(1)
                await sql(env.c.engine, "UPDATE jobs SET cancel_requested = true")
            return out

        monkeypatch.setattr(pg(), "check_variant", cancelling)
        row = await go(env, rig, slot, ok=False)
        assert row["status"] == "cancelled"
        (first,) = await overlays(env, photo)
        assert first["deleted_at"] is not None
        assert await post_count(env) == 0
        await go(env, rig, slot)
        (v,) = await variants(env)
        (live,) = await overlays(env, photo, live=True)
        assert v["asset_id"] == live["id"]

    async def test_fr_e4_9_a_slot_gone_during_the_draft_discards_the_composite(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await env.ready()
        photo, _ = await owner_photo(env, rig)
        slot = await add_slot(env)

        async def delete_slot() -> None:
            await sql(env.c.engine, "DELETE FROM calendar_slots WHERE id = :i", i=slot)

        fired = before_check(monkeypatch, delete_slot)
        row = await go(env, rig, slot)
        assert fired
        assert row["result"] == {"outcome": "skipped"}
        (comp,) = await overlays(env, photo)
        assert comp["deleted_at"] is not None

    async def test_fr_e4_9_a_post_written_during_the_draft_discards_the_composite(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await env.ready()
        photo, _ = await owner_photo(env, rig)
        slot = await add_slot(env)

        async def write_post() -> None:
            await add_post(env, slot)

        fired = before_check(monkeypatch, write_post)
        row = await go(env, rig, slot)
        assert fired
        assert row["result"]["outcome"] == "exists"
        (comp,) = await overlays(env, photo)
        assert comp["deleted_at"] is not None

    async def test_fr_e4_9_a_failed_post_write_leaves_no_orphan_and_a_rerun_one_composite(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await env.ready()
        photo, _ = await owner_photo(env, rig)
        slot = await add_slot(env)
        bp = importlib.import_module("app.services.brand_profile")
        original = bp._lock_brand
        calls: list[int] = []

        async def flaky(*a: Any, **kw: Any) -> Any:
            if not calls:  # the composite is stored: the post write fails
                calls.append(1)
                raise RuntimeError("lock failed")
            return await original(*a, **kw)

        monkeypatch.setattr(bp, "_lock_brand", flaky)
        await go(env, rig, slot, ok=False)
        assert calls
        (first,) = await overlays(env, photo)
        assert first["deleted_at"] is not None
        assert await post_count(env) == 0
        await go(env, rig, slot)
        (v,) = await variants(env)
        (live,) = await overlays(env, photo, live=True)
        assert v["asset_id"] == live["id"] != first["id"]

    async def test_fr_e4_11_consecutive_posts_rotate_over_the_photos(
        self, env: Env, rig: Rig
    ) -> None:
        await env.ready()
        await owner_photo(env, rig)
        await owner_photo(env, rig, left="#C02040", right="#2040C0")
        parents = []
        for days in (3, 4):
            await go(env, rig, await add_slot(env, days=days))
            asset = await asset_row(env, (await variants(env))[-1]["asset_id"])
            assert asset["variant"] == "overlay"
            parents.append(asset["parent_id"])
        assert parents[0] != parents[1]
