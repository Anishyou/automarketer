"""The analytics breakdown, top posts and CSV (FR-I2, FR-I3, FR-I6), on the metrics fixtures of
test_analytics: NOW is 2026-03-02 12:30 in Pacific/Auckland."""

import csv
import io
import json
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import insights
from tests.conftest import Committed
from tests.helpers import as_, sql
from tests.integration import test_analytics
from tests.integration.test_analytics import (
    NOW,
    Posted,
    add_brand,
    add_clicks,
    add_post,
    add_snapshot,
    error_code,
    live,
    mod,
)

# The fixtures by name: pytest collects them from this module.
web = test_analytics.web
other_workspace = test_analytics.other_workspace

HOUR = timedelta(hours=1)


async def get(
    web: httpx.AsyncClient, c: Committed, brand: uuid.UUID, path: str, role: str = "viewer"
) -> httpx.Response:
    token = await c.sign_in(role)
    return await web.get(f"/v1/brands/{brand}/analytics/{path}", headers=as_(token))


async def measured(
    c: Committed,
    brand: uuid.UUID,
    *,
    at: datetime = NOW - timedelta(days=1),
    pillar: str = "Menu hero",
    platform: str = "instagram",
    reach: int | None = 100,
    likes: int | None = 5,
    **more: Any,
) -> Posted:
    """A live post with one snapshot; no snapshot when both numbers are None."""
    e, ws = c.engine, c.workspace_id
    p = await add_post(e, ws, brand, (platform,))
    await sql(
        e,
        "UPDATE calendar_slots SET pillar = :p "
        "WHERE id = (SELECT slot_id FROM posts WHERE id = :i)",
        p=pillar,
        i=p.post_id,
    )
    await live(e, ws, p, platform, at)
    if reach is not None or likes is not None:
        await add_snapshot(
            e, ws, p.post_id, p.variants[platform], platform, "24h", reach=reach, likes=likes,
            **more,
        )  # fmt: skip
    return p


async def add_photo(c: Committed, brand: uuid.UUID, **values: Any) -> uuid.UUID:
    asset = mod("app.domain.assets").Asset(
        **{
            "workspace_id": c.workspace_id,
            "brand_id": brand,
            "variant": "original",
            "type": "image",
            "source": "uploaded",
            "name": "a",
            "ext": "png",
            "size_bytes": 1,
        }
        | values
    )
    async with AsyncSession(c.engine, expire_on_commit=False) as s:
        s.add(asset)
        await s.commit()
    return uuid.UUID(str(asset.id))


async def show(c: Committed, p: Posted, asset_id: uuid.UUID, slides: int = 0) -> None:
    await sql(
        c.engine,
        "UPDATE post_variants SET asset_id = :a, slides = CAST(:s AS jsonb) WHERE post_id = :p",
        a=asset_id,
        s=json.dumps([str(uuid.uuid4()) for _ in range(slides)]),
        p=p.post_id,
    )


class TestBreakdown:
    async def test_fr_i2_the_best_pillar_needs_enough_posts_and_something_to_beat(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        brand = await add_brand(committed.engine, committed.workspace_id)
        for _ in range(3):
            await measured(committed, brand, pillar="Menu hero", likes=4)
        for _ in range(2):
            await measured(committed, brand, pillar="Offers", likes=50)
        body = (await get(web, committed, brand, "breakdown")).json()
        assert body["best_pillar"] is None  # two posts prove nothing, and one pillar beats nobody
        assert [(g["value"], g["rated_posts"]) for g in body["pillars"]] == [
            ("Offers", 2),
            ("Menu hero", 3),
        ]
        await measured(committed, brand, pillar="Offers", likes=8, reach=200)
        body = (await get(web, committed, brand, "breakdown")).json()
        assert body["best_pillar"] == "Offers"
        assert body["pillars"][0] == {
            "value": "Offers",
            "posts": 3,
            "rated_posts": 3,
            "reach": 400,
            "engagements": 108,
            "saves": None,
            "engagement_rate": 0.27,
        }
        # Every post was an image that went live in the same hour.
        assert (body["best_format"], body["best_hour"]) == (None, None)
        assert [g["value"] for g in body["formats"]] == ["image"]

    async def test_fr_i2_formats_are_what_was_published(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        brand = await add_brand(committed.engine, committed.workspace_id)
        photo = await add_photo(committed, brand)
        video = await add_photo(committed, brand, type="video", ext="mp4")
        for _ in range(3):
            await show(committed, await measured(committed, brand, likes=1), photo)
            await show(committed, await measured(committed, brand, likes=9), photo, slides=2)
        await show(committed, await measured(committed, brand, likes=2), video)
        body = (await get(web, committed, brand, "breakdown")).json()
        assert {g["value"]: g["posts"] for g in body["formats"]} == {
            "carousel": 3,
            "image": 3,
            "video": 1,
        }
        assert body["best_format"] == "carousel"

    async def test_fr_i2_hours_and_days_are_the_brands_own(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        brand = await add_brand(committed.engine, committed.workspace_id)
        noon = NOW - timedelta(minutes=30) - timedelta(days=1)  # 12:00 in Auckland, 1 March
        for n in range(3):
            await measured(committed, brand, at=noon + n * timedelta(minutes=10), likes=9)
            await measured(committed, brand, at=noon + 6 * HOUR, likes=2)
        await measured(committed, brand, at=noon + 13 * HOUR, reach=None, likes=None)
        body = (await get(web, committed, brand, "breakdown?from=2026-02-28&to=2026-03-03")).json()
        assert body["best_hour"] == 12
        assert [(g["value"], g["posts"]) for g in body["hours"]] == [(12, 3), (18, 3), (1, 1)]
        assert [(d["date"], d["posts"], d["reach"]) for d in body["days"]] == [
            ("2026-02-28", 0, None),
            ("2026-03-01", 6, 600),
            ("2026-03-02", 1, None),
        ]

    async def test_fr_i2_a_platform_filter_reaches_every_number(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        brand = await add_brand(e, ws)
        ig = await measured(committed, brand, reach=100)
        fb = await measured(committed, brand, platform="facebook", reach=40)
        await add_clicks(e, ws, ig, "instagram", NOW - HOUR, 2)
        await add_clicks(e, ws, fb, "facebook", NOW - HOUR, 1)
        for platform, posts, reach, clicks in (
            ("", 2, 140, 3),
            ("?platform=instagram", 1, 100, 2),
            ("?platform=facebook", 1, 40, 1),
            ("?platform=gbp", 0, None, 0),
        ):
            o = (await get(web, committed, brand, "overview" + platform)).json()
            assert (o["posts_published"], o["reach"], o["link_clicks"]) == (posts, reach, clicks)
            b = (await get(web, committed, brand, "breakdown" + platform)).json()
            assert sum(d["posts"] for d in b["days"]) == posts
            t = (await get(web, committed, brand, "top-posts" + platform)).json()
            assert len(t["items"]) == posts
            r = await get(web, committed, brand, "posts.csv" + platform)
            assert len(list(csv.reader(io.StringIO(r.text)))) == 1 + posts

    @pytest.mark.parametrize("path", ["breakdown", "top-posts", "posts.csv"])
    async def test_fr_i2_a_window_is_checked_and_a_foreign_brand_unknown(
        self,
        path: str,
        web: httpx.AsyncClient,
        committed: Committed,
        other_workspace: uuid.UUID,
    ) -> None:
        brand = await add_brand(committed.engine, committed.workspace_id)
        for query in ("from=2025-11-01&to=2026-02-02", "from=2026-03-02&to=2026-03-02"):
            r = await get(web, committed, brand, f"{path}?{query}")
            assert (r.status_code, error_code(r)) == (422, "invalid_range")
        r = await get(web, committed, brand, f"{path}?platform=myspace")
        assert r.status_code == 422
        foreign = await add_brand(committed.engine, other_workspace)
        r = await get(web, committed, foreign, path)
        assert (r.status_code, error_code(r)) == (404, "brand_not_found")


class TestTopPosts:
    async def test_fr_i3_the_ten_with_the_most_engagements_come_first(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        brand = await add_brand(committed.engine, committed.workspace_id)
        posts = [await measured(committed, brand, likes=n) for n in range(12)]
        await measured(committed, brand, reach=None, likes=None)  # not measured yet
        items = (await get(web, committed, brand, "top-posts")).json()["items"]
        assert [i["post_id"] for i in items] == [str(p.post_id) for p in reversed(posts[2:])]

    async def test_fr_i3_a_post_comes_with_its_prompts_picture_clicks_and_cost(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        brand = await add_brand(e, ws)
        made = {"provider": "fake", "model": "fake-image", "source": "generated"}
        photo = await add_photo(committed, brand, prompt_used="A bowl of ramen, side light", **made)
        small = await add_photo(
            committed, brand, variant="thumbnail", parent_id=photo, prompt_used="x", **made
        )
        p = await measured(committed, brand, saves=3)
        await show(committed, p, photo)
        await add_clicks(e, ws, p, "instagram", NOW - HOUR, 2)
        await sql(
            e,
            "INSERT INTO usage_records (id, workspace_id, slot_id, provider, model, input_tokens,"
            " output_tokens, cost_usd, duration_ms) SELECT gen_random_uuid(), :w, slot_id, 'fake',"
            " 'fake', 1, 1, :c, 1 FROM posts WHERE id = :p",
            w=ws,
            c=Decimal("0.04"),
            p=p.post_id,
        )
        (item,) = (await get(web, committed, brand, "top-posts")).json()["items"]
        assert f"{small}.png" in item.pop("image_url")
        assert item.pop("published_at").startswith("2026-02-28T23:30")
        assert item == {
            "post_id": str(p.post_id),
            "platform": "instagram",
            "url": None,
            "text": "Tonkotsu ramen: 18 hours in the pot.",
            "alt_text": "A bowl of tonkotsu ramen",
            "pillar": "Menu hero",
            "format": "image",
            "idea": "Tonkotsu, 18 hours in the pot",
            "image_prompt": "A bowl of ramen, side light",
            "reach": 100,
            "engagements": 8,
            "saves": 3,
            "engagement_rate": 0.08,
            "link_clicks": 2,
            "cost_usd": 0.04,
        }

    async def test_fr_i3_a_video_shows_its_first_scene_and_no_prompt(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        brand = await add_brand(committed.engine, committed.workspace_id)
        scene = await add_photo(committed, brand)
        a = mod("app.services.assets")
        video = await add_photo(
            committed, brand, type="video", ext="mp4", source="uploaded",
            provider=a.RENDER_PROVIDER, model=a.RENDER_MODEL, prompt_used=json.dumps([str(scene)]),
        )  # fmt: skip
        p = await measured(committed, brand)
        await show(committed, p, video)
        (item,) = (await get(web, committed, brand, "top-posts")).json()["items"]
        assert (item["format"], item["image_prompt"]) == ("video", None)
        assert f"{scene}.png" in item["image_url"]
        await sql(committed.engine, "UPDATE assets SET deleted_at = now() WHERE id = :i", i=scene)
        (item,) = (await get(web, committed, brand, "top-posts")).json()["items"]
        assert item["image_url"] is None


class TestCsv:
    async def test_fr_i6_a_row_per_post_with_its_numbers_exports_and_removed_posts_too(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        brand = await add_brand(e, ws)
        zipped = await add_post(e, ws, brand, ("facebook",), status="exported")
        await live(
            e, ws, zipped, "facebook", NOW - 3 * HOUR, remote_id=None, export_key="w/b/e.zip"
        )
        p = await measured(committed, brand, at=NOW - 2 * HOUR, saves=1)
        await add_clicks(e, ws, p, "instagram", NOW - HOUR, 2)
        await sql(
            e, "UPDATE publish_attempts SET unpublished_at = now() WHERE post_id = :p", p=p.post_id
        )
        failed = await add_post(e, ws, brand, status="failed")
        await live(e, ws, failed, "instagram", NOW - HOUR, status="failed")
        r = await get(web, committed, brand, "posts.csv")
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("text/csv")
        assert r.headers["content-disposition"] == (
            'attachment; filename="posts-2026-02-03-to-2026-03-02.csv"'
        )
        assert r.content.startswith(b"\xef\xbb\xbf")
        first, second = csv.DictReader(io.StringIO(r.content.decode("utf-8-sig")))
        assert tuple(first) == insights.COLUMNS
        assert (first["post_id"], first["status"], first["reach"]) == (
            str(zipped.post_id),
            "exported",
            "",
        )
        assert second["published_at"] == "2026-03-02T10:30:00+13:00"
        assert second["caption"] == "Tonkotsu ramen: 18 hours in the pot.\n\n#ramen"
        assert {
            k: second[k] for k in ("status", "measured_after", "reach", "likes", "comments")
        } == {
            "status": "removed",
            "measured_after": "24h",
            "reach": "100",
            "likes": "5",
            "comments": "",
        }
        assert (second["engagements"], second["engagement_rate"], second["link_clicks"]) == (
            "6",
            "0.06",
            "2",
        )

    async def test_fr_i6_text_never_runs_as_a_formula(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        brand = await add_brand(committed.engine, committed.workspace_id)
        p = await measured(committed, brand, pillar='=HYPERLINK("https://evil.example")')
        await sql(
            committed.engine,
            "UPDATE post_variants SET text = '@nori says hi' WHERE post_id = :p",
            p=p.post_id,
        )
        r = await get(web, committed, brand, "posts.csv")
        (row,) = csv.DictReader(io.StringIO(r.content.decode("utf-8-sig")))
        assert row["pillar"].startswith("'=")
        assert row["caption"].startswith("'@nori")
