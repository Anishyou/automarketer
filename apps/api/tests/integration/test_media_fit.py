"""FR-H5: a photo whose renditions break a platform's media rules gets one that fits, made with the
review check or the publish run; the real publishers over the in-process FakeAggregator."""

import importlib
import io
import json
import uuid
from datetime import timedelta
from functools import partial
from typing import Any

import pytest
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import Committed
from tests.helpers import SeededPost, link_brand, park_notices, seed_post, sql
from tests.integration import test_review
from tests.integration.test_calendar import Env, rows
from tests.integration.test_post_generation import Rig
from tests.integration.test_review_validation import (
    NO_IMAGE,
    platform_messages,
    queue_check,
    real_publishers,
    run_ok,
    variant_row,
)

# The fixtures by name: pytest collects them from this module.
review_env = test_review.env
rig = test_review.rig

NOW = timedelta(minutes=-1)


def mod(name: str) -> Any:
    return importlib.import_module(name)


def picture(size: tuple[int, int], fmt: str = "WEBP") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, "red").save(buf, fmt)
    return buf.getvalue()


@pytest.fixture
async def env(review_env: Env) -> Env:
    await test_review.ready(review_env)
    await park_notices(review_env.c.engine)
    return review_env


async def post_with(
    env: Env,
    rig: Rig,
    data: bytes,
    *,
    platform: str = "instagram",
    status: str = "needs_review",
    starts_in: timedelta = timedelta(days=3),
) -> tuple[SeededPost, uuid.UUID]:
    """A post of the env's brand on an uploaded photo; returns it and the photo's id."""
    async with AsyncSession(env.c.engine, expire_on_commit=False) as s:
        user = (await rows(env.c.engine, "SELECT id FROM users LIMIT 1"))[0]["id"]
        view = await mod("app.services.assets").upload(
            s, rig.storage, env.c.workspace_id, env.brand_id, user, data, "ramen", logo=False
        )
    asset_id = uuid.UUID(str(view.asset.id))
    post = await seed_post(
        env.c.engine,
        env.c.workspace_id,
        brand_id=env.brand_id,
        platforms=(platform,),
        status=status,
        starts_in=starts_in,
        asset=False,
        flags=[],
    )
    await sql(
        env.c.engine,
        "UPDATE post_variants SET asset_id = :a, visual_source = 'uploaded' WHERE id = :i",
        a=asset_id,
        i=post.variants[platform],
    )
    return post, asset_id


async def fits(c: Committed, asset_id: uuid.UUID) -> list[dict[str, Any]]:
    return await rows(
        c.engine,
        "SELECT * FROM assets WHERE parent_id = :a AND variant LIKE 'fit:%' ORDER BY id",
        a=asset_id,
    )


async def publish(env: Env, rig: Rig, s: SeededPost) -> list[dict[str, Any]]:
    """Schedules and publishes the due post; returns what the partner was asked to post."""
    publishers = real_publishers(rig.storage)
    engine = env.c.engine
    await sql(engine, "UPDATE jobs SET status = 'succeeded' WHERE status IN ('queued', 'running')")
    await mod("app.workers.scheduler").tick(engine, publishers=publishers)
    (post,) = await rows(engine, "SELECT * FROM posts WHERE id = :i", i=s.post_id)
    assert post["publish_job_id"] is not None
    queue = mod("app.workers.queue")
    ctx = queue.JobContext(
        post["publish_job_id"], env.c.workspace_id, 1, queue.JobQueue(engine, "direct", 300)
    )
    run = partial(
        mod("app.workers.handlers.publish").run, publishers=publishers, storage=rig.storage
    )
    await run(ctx, {"post_id": str(s.post_id)})
    sent = publishers["instagram"].client.fake.requests
    return [json.loads(r.content) for r in sent if r.url.path == "/api/post"]


class TestReviewCheck:
    async def test_fr_h5_a_webp_gets_a_jpeg_once_and_the_partner_route(
        self, env: Env, rig: Rig
    ) -> None:
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id)
        s, asset_id = await post_with(env, rig, picture((1200, 900)))
        for _ in range(2):
            await run_ok(env, rig, await queue_check(env, s), real_publishers(rig.storage))
        (fit,) = await fits(env.c, asset_id)
        assert (fit["variant"], fit["ext"]) == ("fit:instagram", "jpg")
        assert (fit["type"], fit["source"], fit["brand_id"]) == ("image", "uploaded", env.brand_id)
        key = mod("app.providers.storage.keys").asset_key(
            env.c.workspace_id, env.brand_id, fit["id"], "jpg"
        )
        with Image.open(io.BytesIO(await rig.storage.get(key))) as im:
            assert im.format == "JPEG"
            assert im.size == (fit["width"], fit["height"]) == (720, 900)  # the 4:5 crop's
        async with AsyncSession(env.c.engine) as db:
            media, route = await mod("app.services.publishing").route_for(
                db, brand_id=env.brand_id, platform="instagram", asset_ids=[asset_id]
            )
            view = await mod("app.services.assets").get(db, asset_id, env.c.workspace_id)
        assert [m.key for m in media] == [key]
        assert route is not None
        assert sorted(d.variant for d in view.derived) == [
            "16:9",
            "1:1",
            "4:5",
            "9:16",
            "thumbnail",
        ]

    async def test_fr_h5_a_photo_that_already_fits_gets_none(self, env: Env, rig: Rig) -> None:
        s, asset_id = await post_with(env, rig, picture((1200, 900), "PNG"))
        await run_ok(env, rig, await queue_check(env, s), real_publishers(rig.storage))
        assert await fits(env.c, asset_id) == []

    async def test_fr_h5_a_photo_too_small_to_fit_stays_an_export(self, env: Env, rig: Rig) -> None:
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id)
        s, asset_id = await post_with(env, rig, picture((90, 90)), platform="gbp")
        await run_ok(env, rig, await queue_check(env, s, "gbp"), real_publishers(rig.storage))
        assert await fits(env.c, asset_id) == []
        assert platform_messages((await variant_row(env, s, "gbp"))["review_flags"]) == []

    async def test_fr_h5_a_failed_transcode_never_fails_the_check(
        self, env: Env, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken(*_: Any, **__: Any) -> None:
            raise OSError("no memory")

        monkeypatch.setattr("app.services.asset_media.fit_image", broken)
        s, asset_id = await post_with(env, rig, picture((1200, 900)))
        await run_ok(env, rig, await queue_check(env, s), real_publishers(rig.storage))
        assert await fits(env.c, asset_id) == []
        assert NO_IMAGE not in platform_messages((await variant_row(env, s))["review_flags"])


class TestPublish:
    @pytest.mark.parametrize("platform", ["instagram", "facebook", "gbp", "linkedin"])
    async def test_fr_h5_a_webp_photo_goes_live_instead_of_into_a_zip(
        self, platform: str, env: Env, rig: Rig
    ) -> None:
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id, (platform,))
        s, asset_id = await post_with(
            env, rig, picture((1200, 900)), platform=platform, status="approved", starts_in=NOW
        )
        (body,) = await publish(env, rig, s)
        (fit,) = await fits(env.c, asset_id)
        assert len(body["mediaUrls"]) == 1
        assert f"{fit['id']}.jpg" in body["mediaUrls"][0]
        (post,) = await rows(env.c.engine, "SELECT status FROM posts WHERE id = :i", i=s.post_id)
        assert post["status"] == "published"

    async def test_fr_h5_without_a_connection_the_zip_holds_the_jpeg(
        self, env: Env, rig: Rig
    ) -> None:
        s, asset_id = await post_with(
            env, rig, picture((1200, 900)), status="approved", starts_in=NOW
        )
        assert await publish(env, rig, s) == []
        assert len(await fits(env.c, asset_id)) == 1
        (attempt,) = await rows(
            env.c.engine, "SELECT * FROM publish_attempts WHERE post_id = :i", i=s.post_id
        )
        assert (attempt["status"], attempt["via_aggregator"]) == ("succeeded", False)


class TestDelete:
    async def test_fr_h5_the_fit_goes_and_comes_back_with_its_photo(
        self, env: Env, rig: Rig
    ) -> None:
        s, asset_id = await post_with(env, rig, picture((1200, 900)))
        await run_ok(env, rig, await queue_check(env, s), real_publishers(rig.storage))
        assets = mod("app.services.assets")
        async with AsyncSession(env.c.engine) as db:
            await assets.delete(db, asset_id, env.c.workspace_id)
        (fit,) = await fits(env.c, asset_id)
        assert fit["deleted_at"] is not None
        async with AsyncSession(env.c.engine) as db:
            await assets.restore(db, asset_id, env.c.workspace_id)
        (fit,) = await fits(env.c, asset_id)
        assert fit["deleted_at"] is None

    async def test_fr_h5_a_deleted_photo_gets_no_fit(self, env: Env, rig: Rig) -> None:
        _, asset_id = await post_with(env, rig, picture((1200, 900)))
        assets = mod("app.services.assets")
        async with AsyncSession(env.c.engine) as db:
            await assets.delete(db, asset_id, env.c.workspace_id)
        await mod("app.services.publishing").fit_media(
            env.c.engine, rig.storage, [asset_id], "instagram"
        )
        assert await fits(env.c, asset_id) == []
