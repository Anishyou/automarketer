"""Carousels (FR-E2): writing, reviewing, approving by email and publishing a post of 3 to 5
photos."""

import io
import json
import uuid
import zipfile
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from tests.conftest import Committed
from tests.helpers import sql
from tests.integration.test_aggregator_publishing import Agg, mod
from tests.integration.test_approval_links import open_rig
from tests.integration.test_calendar import Env, scalar
from tests.integration.test_digest import Outbox, run_digest, team
from tests.integration.test_post_generation import Rig, add_asset, add_slot, go, variants
from tests.integration.test_publishing import PAST, attempts_of, counts, post_row
from tests.integration.test_publishing import Rig as Publish
from tests.integration.test_review import (
    approve,
    call,
    code,
    edit,
    env,
    events,
    ig,
    make_post,
    pending,
    photo,
    ready,
    reject,
    rig,
    run_jobs,
    variant,
)

__all__ = ["env", "rig"]


async def carousel(env: Env, rig: Rig, n: int = 4, **kw: Any) -> tuple[uuid.UUID, list[uuid.UUID]]:
    """A post in review with `n` photos, and the photos in order."""
    photos = [await photo(env, rig, alt=f"Photo {i}") for i in range(n)]
    post = await make_post(env, asset_id=photos[0], **kw)
    await slides_of(env.c.engine, post, photos[1:])
    return post, photos


class NoCancel:
    async def raise_if_cancelled(self) -> None: ...


async def slides_of(engine: AsyncEngine, post: uuid.UUID, ids: list[uuid.UUID]) -> None:
    await sql(
        engine,
        "UPDATE post_variants SET slides = CAST(:s AS jsonb) WHERE post_id = :p",
        s=json.dumps([str(i) for i in ids]),
        p=post,
    )


async def base_of(env: Env, asset_id: uuid.UUID) -> str:
    """The photo behind a cover with the hook printed on it."""
    return str(
        await scalar(
            env.c.engine, "SELECT coalesce(parent_id, id) FROM assets WHERE id = :i", i=asset_id
        )
    )


class TestWriting:
    @pytest.mark.parametrize(("photos", "slides"), [(3, 2), (7, 4)])
    async def test_fr_e2_a_carousel_slot_gets_three_to_five_photos(
        self, env: Env, rig: Rig, photos: int, slides: int
    ) -> None:
        await ready(env)
        added = [str((await add_asset(env, rig))[0]) for _ in range(photos)]
        await go(env, rig, await add_slot(env, fmt="carousel"))
        (v,) = await variants(env)
        used = [await base_of(env, v["asset_id"]), *v["slides"]]
        assert used == added[::-1][: slides + 1]  # the newest first, none twice
        assert v["ai_generated"] is False
        assert len(rig.mod.calls) == 1 + slides + 1  # the text and every photo

        # The next one starts with the photos not used yet.
        if photos == 7:
            await go(env, rig, await add_slot(env, fmt="carousel", days=4))
            second = (await variants(env))[1]
            first = await base_of(env, second["asset_id"])
            assert {first, second["slides"][0]} == set(added[:2])

    @pytest.mark.parametrize(
        ("platform", "photos", "why"),
        [
            ("instagram", 2, "a carousel needs at least 3 real photos."),
            ("instagram", 0, "carousels are made only from real photos."),
            ("gbp", 4, "Google Business Profile posts show only one."),
        ],
    )
    async def test_fr_e2_a_carousel_slot_falls_back_to_one_image(
        self, env: Env, rig: Rig, platform: str, photos: int, why: str
    ) -> None:
        await ready(env)
        for _ in range(photos):
            await add_asset(env, rig)
        await go(env, rig, await add_slot(env, platform, fmt="carousel"))
        (v,) = await variants(env)
        assert v["slides"] == []
        assert v["visual_reason"].endswith(why)

    async def test_fr_e2_a_new_version_avoids_every_photo_of_a_carousel_with_bad_images(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        spare = await photo(env, rig)
        post, _ = await carousel(env, rig, 3)
        assert (await reject(env, post, reasons=["bad_image"])).status_code == 200
        await run_jobs(env, rig, await pending(env, post))
        v = await variant(env, post)
        assert (await base_of(env, v["asset_id"]), v["slides"]) == (str(spare), [])


class TestReview:
    async def test_fr_e2_the_reviewer_changes_the_photos_and_their_order(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post, (_, one, two, three) = await carousel(env, rig)
        new = await photo(env, rig, source="generated")
        r = await edit(env, post, ig(slide_ids=[str(three), str(new), str(one)]))
        assert r.status_code == 200, r.text
        (v,) = r.json()["post"]["variants"]
        assert v["slide_ids"] == [str(three), str(new), str(one)]
        assert v["ai_generated"] is True  # one AI image is enough for the label
        (event,) = await events(env, post)
        assert event["diff"] == [
            {
                "field": "slides",
                "platform": "instagram",
                "from": [str(one), str(two), str(three)],
                "to": [str(three), str(new), str(one)],
            }
        ]
        await run_jobs(env, rig, uuid.UUID(r.json()["job_id"]))
        assert (await approve(env, post, 2)).status_code == 200

    async def test_fr_e2_a_slide_can_become_the_first_photo(self, env: Env, rig: Rig) -> None:
        post, (_, one, two, three) = await carousel(env, rig)
        r = await edit(env, post, ig(asset_id=str(two)))
        (v,) = r.json()["post"]["variants"]
        assert (v["asset_id"], v["slide_ids"]) == (str(two), [str(one), str(three)])

    async def test_fr_e2_a_deleted_photo_blocks_until_it_is_taken_out_or_restored(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post, (_, one, two, three) = await carousel(env, rig)
        assert (await call(env, "DELETE", f"/v1/assets/{two}")).status_code == 204
        r = await approve(env, post)
        assert code(r) == (409, "post_blocked")
        assert r.json()["error"]["details"]["flags"] == ["block:slide_deleted"]
        # Other changes stay possible, and the check covers the deleted photo: it can come back.
        r = await edit(env, post, ig(slide_ids=[str(three), str(two)]))
        await run_jobs(env, rig, uuid.UUID(r.json()["job_id"]))
        assert len(rig.mod.calls) == 4
        assert code(await approve(env, post, 2)) == (409, "post_blocked")
        r = await edit(env, post, ig(slide_ids=[str(three)]), version=2)
        await run_jobs(env, rig, uuid.UUID(r.json()["job_id"]))
        assert (await approve(env, post, 3)).status_code == 200
        assert (await call(env, "POST", f"/v1/assets/{two}/restore")).status_code == 200
        r = await call(env, "GET", f"/v1/posts/{post}")
        assert r.json()["variants"][0]["slide_ids"] == [str(three)]

    async def test_fr_e2_an_owner_photo_leaves_slides_the_reviewer_picked(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post, (cover, one, two, _) = await carousel(env, rig, source="crawled")
        r = await edit(env, post, ig(slide_ids=[str(two), str(one)]))
        await run_jobs(env, rig, uuid.UUID(r.json()["job_id"]))
        await photo(env, rig, source="owner")
        review = mod("app.services.review")
        done = await review.repick(env.c.engine, env.c.workspace_id, env.brand_id, NoCancel())
        assert done["posts"] == 0
        v = await variant(env, post)
        assert (v["asset_id"], v["slides"]) == (cover, [str(two), str(one)])

    async def test_fr_e2_what_a_carousel_cannot_hold_is_refused(self, env: Env, rig: Rig) -> None:
        post, (cover, one, *_) = await carousel(env, rig)
        gone = await photo(env, rig)
        await sql(env.c.engine, "UPDATE assets SET deleted_at = now() WHERE id = :i", i=gone)
        for ids, refusal in (
            ([cover], "photo_repeated"),
            ([one, one], "photo_repeated"),
            ([gone], "asset_not_usable"),
            ([uuid.uuid4()], "asset_not_usable"),
        ):
            r = await edit(env, post, ig(slide_ids=[str(i) for i in ids]))
            assert code(r) == (422, refusal)
        too_many = [str(uuid.uuid4()) for _ in range(5)]
        assert (await edit(env, post, ig(slide_ids=too_many))).status_code == 422
        bare = await make_post(env)
        assert code(await edit(env, bare, ig(slide_ids=[str(one)]))) == (
            422,
            "carousel_needs_photo",
        )
        google = await make_post(env, platform="gbp", asset_id=cover)
        r = await edit(env, google, {"platform": "gbp", "slide_ids": [str(one)]})
        assert code(r) == (422, "carousel_not_supported")

    async def test_fr_e2_every_photo_is_moderated(self, env: Env, rig: Rig) -> None:
        await ready(env)
        post, _ = await carousel(env, rig)
        r = await edit(env, post, ig(text="New words."))
        await run_jobs(env, rig, uuid.UUID(r.json()["job_id"]))
        assert len(rig.mod.calls) == 5


@pytest.fixture
def storage(tmp_path: Path) -> Any:
    return mod("app.providers.storage.local").LocalDiskStorage(tmp_path, signing_key=b"k" * 32)


async def picture(r: Any, brand_id: uuid.UUID, alt: str = "") -> uuid.UUID:
    """An uploaded photo without stored bytes."""
    asset = mod("app.domain.assets").Asset(
        workspace_id=r.c.workspace_id,
        brand_id=brand_id,
        variant="original",
        type="image",
        source="uploaded",
        name="a.png",
        ext="png",
        size_bytes=5,
        width=1000,
        height=1000,
        alt_text=alt,
    )
    async with AsyncSession(r.engine, expire_on_commit=False) as db:
        db.add(asset)
        await db.commit()
    return uuid.UUID(str(asset.id))


async def test_fr_g6_the_email_and_its_page_show_every_photo(
    committed: Committed, storage: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with open_rig(committed, monkeypatch) as r:
        await team(committed)
        s = await r.post(starts_in=timedelta(days=1))
        extra = [await picture(r, s.brand_id, f"Photo {i}") for i in range(2)]
        await slides_of(r.engine, s.post_id, extra)
        outbox = Outbox()
        job = await run_digest(r, outbox, storage, [s.brand_id])
        assert job["status"] == "succeeded", job["error"]
        email = outbox.sent[0]
        assert email.html.count("<img") == 3
        assert 'alt="Photo 1"' in email.html
        assert "Carousel of 3 photos" in email.html
        assert "Carousel of 3 photos" in email.text

        # A photo taken out after the email: the page says the photos changed.
        member = await r.member()
        link = await r.link(s, member)
        await sql(
            r.engine,
            "UPDATE approval_links SET shown = shown || CAST(:s AS jsonb) WHERE id = :i",
            s=json.dumps({"slides": [str(i) for i in extra]}),
            i=link.id,
        )
        change = {"platform": "instagram", "slide_ids": [str(extra[1])]}
        await r.app(
            member, "PATCH", f"/v1/posts/{s.post_id}", {"base_version": 1, "variants": [change]}
        )
        body = (await r.tap(link.approve)).json()
        assert body["state"] == "changed"
        assert [c["field"] for c in body["changes"]] == ["photo"]
        assert [p["alt"] for p in body["post"]["more_photos"]] == ["Photo 1"]


class TestPublishing:
    async def post(self, r: Publish, n: int = 3, platform: str = "instagram") -> tuple[Any, Any]:
        """A due, approved post of `n` photos, and the photos' ids."""
        s = await r.seed(starts_in=PAST, platforms=(platform,))
        ids = []
        for i in range(n - 1):
            asset_id = await picture(r, s.brand_id)
            key = mod("app.providers.storage.keys").asset_key(
                r.c.workspace_id, s.brand_id, asset_id, "png"
            )
            await r.storage.put(key, f"png-{i}".encode())
            ids.append(asset_id)
        await slides_of(r.engine, s.post_id, ids)
        assert await r.tick() == counts(scheduled=1, claimed=1)
        return s, ids

    async def test_fr_e2_a_carousel_is_sent_as_one_post_in_order(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Publish(committed, storage)
        a = Agg(r)
        s, ids = await self.post(r)
        await a.link(s.brand_id)
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "published"
        (request,) = a.sent()
        urls = json.loads(request.content)["mediaUrls"]
        assert len(urls) == 3
        assert [str(i) in url for i, url in zip(ids, urls[1:], strict=True)] == [True, True]

    async def test_fr_e2_a_carousel_with_a_deleted_photo_is_not_sent(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Publish(committed, storage)
        a = Agg(r)
        s, ids = await self.post(r)
        await sql(r.engine, "UPDATE assets SET deleted_at = now() WHERE id = :i", i=ids[1])
        await a.link(s.brand_id)
        await r.run_once()
        assert a.sent() == []
        assert (await post_row(r.engine, s.post_id))["status"] == "failed"

    async def test_fr_e2_one_photo_the_platform_refuses_exports_the_carousel(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Publish(committed, storage)
        a = Agg(r)
        s, ids = await self.post(r)
        await sql(r.engine, "UPDATE assets SET height = 9000 WHERE id = :i", i=ids[1])
        await a.link(s.brand_id)
        await r.run_once()
        assert a.sent() == []
        (attempt,) = await attempts_of(r.engine, s.post_id)
        archive = zipfile.ZipFile(io.BytesIO(await storage.get(attempt["export_key"])))
        names = [n for n in archive.namelist() if n.startswith("media")]
        assert len(names) == 3
        assert names[0].startswith("media-1.")
        assert [archive.read(n) for n in names[1:]] == [b"png-0", b"png-1"]
        assert json.loads(archive.read("post.json"))["media"] == names
