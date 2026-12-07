"""Video posts in the web (FR-F1, FR-G1, FR-G6): `VariantOut.video` / `poster_asset_id` on every
response that returns a post, and `ApprovalPostOut.video_note` on the approval landing page."""

import importlib
import json
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import Committed
from tests.helpers import SeededPost, as_, sql
from tests.integration.test_approval_links import LATE, Member, Rig, open_rig
from tests.integration.test_digest import Outbox, run_digest

MODERATION_FAILED = {
    "level": "block",
    "code": "moderation_failed",
    "message": "Moderation could not run.",
    "match": None,
}
NOTE = "Slideshow video of 5 photos"


@pytest.fixture(autouse=True)
async def isolate(committed: Committed) -> None:
    """The worker and the digest see the whole database: only this test's rows count."""
    await sql(
        committed.engine,
        "UPDATE jobs SET status = 'succeeded' WHERE status IN ('queued', 'running')",
    )
    await sql(committed.engine, "UPDATE brands SET digest = 'off', digest_due_at = NULL")


@pytest.fixture
async def rig(committed: Committed, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Rig]:
    async with open_rig(committed, monkeypatch) as r:
        yield r


@pytest.fixture
def storage(tmp_path: Path) -> Any:
    local = importlib.import_module("app.providers.storage.local")
    return local.LocalDiskStorage(tmp_path, signing_key=b"k" * 32)


def _days(n: int) -> timedelta:
    return timedelta(days=n)


def scene_ids(n: int = 5) -> list[str]:
    return [str(uuid.uuid4()) for _ in range(n)]


async def make_video(
    rig: Rig,
    post: SeededPost,
    *,
    prompt: str | None,
    provider: str = "video_render",
    created_by: uuid.UUID | None = None,
    deleted: bool = False,
) -> None:
    """Turns the post's asset into a video, as TestFR_E2_VideoCards does (renditions first)."""
    assert post.asset_id is not None
    await sql(
        rig.engine, "UPDATE assets SET deleted_at = now() WHERE parent_id = :i", i=post.asset_id
    )
    await sql(
        rig.engine,
        "UPDATE assets SET type = 'video', ext = 'mp4', width = 1080, height = 1920,"
        " provider = :pr, model = 'slideshow', prompt_used = :p, created_by = :c,"
        " deleted_at = CASE WHEN :d THEN now() END WHERE id = :i",
        pr=provider,
        p=prompt,
        c=created_by,
        d=deleted,
        i=post.asset_id,
    )


async def get_post(rig: Rig, member: Member, post: SeededPost) -> dict[str, Any]:
    r = await rig.app(member, "GET", f"/v1/posts/{post.post_id}")
    body: dict[str, Any] = r.json()
    return body


def fields(variant: dict[str, Any]) -> tuple[Any, Any]:
    return variant["video"], variant["poster_asset_id"]


async def one_variant(rig: Rig, member: Member, post: SeededPost) -> dict[str, Any]:
    (variant,) = (await get_post(rig, member, post))["variants"]
    out: dict[str, Any] = variant
    return out


class TestFR_F1_VideoVariants:
    async def test_fr_f1_1_a_rendered_video_answers_video_and_the_first_scene_as_poster(
        self, rig: Rig
    ) -> None:
        member = await rig.member()
        post = await rig.post()
        scenes = scene_ids(5)
        await make_video(rig, post, prompt=json.dumps(scenes))
        variant = await one_variant(rig, member, post)
        assert fields(variant) == (True, scenes[0])

    async def test_fr_f1_2_image_none_unrendered_and_empty_scene_variants(self, rig: Rig) -> None:
        member = await rig.member()
        image = await rig.post()
        assert fields(await one_variant(rig, member, image)) == (False, None)

        none = await rig.post(asset=False)
        assert fields(await one_variant(rig, member, none)) == (False, None)

        by_user = await rig.post()
        await make_video(rig, by_user, prompt=json.dumps(scene_ids()), created_by=member.id)
        assert fields(await one_variant(rig, member, by_user)) == (True, None)

        other = await rig.post()
        await make_video(rig, other, prompt=json.dumps(scene_ids()), provider="somewhere_else")
        assert fields(await one_variant(rig, member, other)) == (True, None)

        empty = await rig.post()
        await make_video(rig, empty, prompt="[]")
        assert fields(await one_variant(rig, member, empty)) == (True, None)

        null = await rig.post()
        await make_video(rig, null, prompt=None)
        assert fields(await one_variant(rig, member, null)) == (True, None)

    async def test_fr_f1_3_a_soft_deleted_rendered_video_is_still_a_video_with_its_poster(
        self, rig: Rig
    ) -> None:
        member = await rig.member()
        post = await rig.post()
        scenes = scene_ids(4)
        await make_video(rig, post, prompt=json.dumps(scenes), deleted=True)
        assert fields(await one_variant(rig, member, post)) == (True, scenes[0])

    def test_fr_f1_12_the_committed_openapi_and_schema_carry_the_new_fields(self) -> None:
        api = Path(__file__).resolve().parents[3] / "web" / "lib" / "api"
        schemas = json.loads((api / "openapi.json").read_text(encoding="utf-8"))["components"][
            "schemas"
        ]
        assert {"video", "poster_asset_id"} <= set(schemas["VariantOut"]["properties"])
        assert "video_note" in schemas["ApprovalPostOut"]["properties"]
        types = (api / "schema.d.ts").read_text(encoding="utf-8")
        for name in ("video:", "poster_asset_id:", "video_note"):
            assert name in types

    def test_fr_f1_7_video_aspect_is_mirrored_in_the_web(self) -> None:
        mod = importlib.import_module("app.services.video_render")
        assert mod.VIDEO_ASPECT == {
            "instagram": "9:16",
            "facebook": "1:1",
            "linkedin": "1:1",
            "gbp": "16:9",
        }, "mirror any change in apps/web/components/post/platform-preview.tsx"


class TestFR_G1_ReviewQueueVideo:
    async def test_fr_g1_4_the_queue_carries_the_fields(self, rig: Rig) -> None:
        member = await rig.member()
        post = await rig.post()
        scenes = scene_ids()
        await make_video(rig, post, prompt=json.dumps(scenes))
        r = await rig.app(member, "GET", f"/v1/workspaces/{rig.c.workspace_id}/review-queue")
        (item,) = r.json()["items"]
        assert item["id"] == str(post.post_id)
        assert fields(item["variants"][0]) == (True, scenes[0])

    async def test_fr_g1_4_the_page_costs_the_same_statements_for_one_and_three_video_posts(
        self, rig: Rig
    ) -> None:
        member = await rig.member()
        path = f"/v1/workspaces/{rig.c.workspace_id}/review-queue"
        first = await rig.post()
        await make_video(rig, first, prompt=json.dumps(scene_ids()))
        engine = rig.engine.sync_engine
        await rig.app(member, "GET", path)  # a warm-up

        async def count() -> tuple[int, int]:
            seen: list[str] = []

            def record(*args: Any) -> None:
                seen.append(args[2])

            listener: Callable[..., None] = record
            event.listen(engine, "before_cursor_execute", listener)
            try:
                r = await rig.client.get(path, headers=as_(member.session))
            finally:
                event.remove(engine, "before_cursor_execute", listener)
            assert r.status_code == 200, r.text
            items = r.json()["items"]
            assert all(i["variants"][0]["video"] is True for i in items)
            return len(items), len(seen)

        one_items, one = await count()
        for _ in range(2):
            more = await rig.post(brand_id=first.brand_id)
            await make_video(rig, more, prompt=json.dumps(scene_ids()))
        three_items, three = await count()
        assert (one_items, three_items) == (1, 3)
        assert one == three

    async def test_fr_g1_5_patching_a_photo_over_the_video_follows_the_new_asset(
        self, rig: Rig
    ) -> None:
        member = await rig.member()
        post = await rig.post()
        await make_video(rig, post, prompt=json.dumps(scene_ids()))
        assets = importlib.import_module("app.domain.assets")
        photo = assets.Asset(
            workspace_id=rig.c.workspace_id,
            brand_id=post.brand_id,
            variant="original",
            type="image",
            source="uploaded",
            name="photo",
            ext="png",
            size_bytes=9,
            width=16,
            height=16,
            alt_text="A bowl of ramen on a counter",
        )
        async with AsyncSession(rig.engine, expire_on_commit=False) as s:
            s.add(photo)
            await s.commit()
        body = {
            "base_version": 1,
            "variants": [
                {
                    "platform": "instagram",
                    "asset_id": str(photo.id),
                    "alt_text": "A bowl of ramen on a counter",
                }
            ],
        }
        r = await rig.app(member, "PATCH", f"/v1/posts/{post.post_id}", body)
        (variant,) = r.json()["post"]["variants"]
        assert variant["asset_id"] == str(photo.id)
        assert fields(variant) == (False, None)
        assert fields(await one_variant(rig, member, post)) == (False, None)

    async def test_fr_g1_6_approve_undo_and_retry_answer_the_fields(self, rig: Rig) -> None:
        member = await rig.member()
        post = await rig.post()
        scenes = scene_ids()
        await make_video(rig, post, prompt=json.dumps(scenes))
        want = (True, scenes[0])
        r = await rig.app(member, "POST", f"/v1/posts/{post.post_id}/approve", {"base_version": 1})
        assert fields(r.json()["variants"][0]) == want
        r = await rig.app(member, "POST", f"/v1/posts/{post.post_id}/undo")
        assert fields(r.json()["post"]["variants"][0]) == want

        blocked = await rig.post(flags=[MODERATION_FAILED])
        other = scene_ids()
        await make_video(rig, blocked, prompt=json.dumps(other))
        r = await rig.app(member, "POST", f"/v1/posts/{blocked.post_id}/retry")
        assert fields(r.json()["post"]["variants"][0]) == (True, other[0])


async def landing(rig: Rig, post: SeededPost, member: Member) -> dict[str, Any]:
    r = await rig.tap((await rig.link(post, member)).approve)
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()["post"]
    return out


class TestFR_G6_VideoNote:
    async def test_fr_g6_8_the_landing_page_marks_a_video_and_keeps_a_photo(self, rig: Rig) -> None:
        member = await rig.member()
        rendered = await rig.post(starts_in=_days(1))
        await make_video(rig, rendered, prompt=json.dumps(scene_ids(5)))
        post = await landing(rig, rendered, member)
        assert post["video_note"] == NOTE
        assert post["photo_url"] is None

        plain = await rig.post(starts_in=_days(2))
        await make_video(rig, plain, prompt=None, created_by=member.id)
        assert (await landing(rig, plain, member))["video_note"] == "Video"

        empty = await rig.post(starts_in=_days(3))
        await make_video(rig, empty, prompt="[]")
        assert (await landing(rig, empty, member))["video_note"] == "Video"

        image = await rig.post(starts_in=_days(4))
        post = await landing(rig, image, member)
        assert post["video_note"] is None
        assert isinstance(post["photo_url"], str)

    async def test_fr_g6_9_a_deleted_video_has_neither_note_nor_photo(self, rig: Rig) -> None:
        member = await rig.member()
        gone = await rig.post()
        await make_video(rig, gone, prompt=json.dumps(scene_ids(5)), deleted=True)
        post = await landing(rig, gone, member)
        assert post["video_note"] is None
        assert post["photo_url"] is None

    async def test_fr_g6_10_the_note_stays_after_the_link_was_used(self, rig: Rig) -> None:
        member = await rig.member()
        video = await rig.post()
        await make_video(rig, video, prompt=json.dumps(scene_ids(5)))
        link = await rig.link(video, member)
        first = await rig.tap(link.approve)
        assert first.status_code == 200, first.text
        (decided,) = await rig.events(video.post_id)
        rig.clock(decided["created_at"] + LATE)
        second = await rig.tap(link.skip)
        assert second.status_code == 200, second.text
        body = second.json()
        assert body["state"] in ("used", "already_approved"), body
        assert body["post"]["video_note"] == NOTE

    async def test_fr_g6_11_the_digest_card_and_the_landing_page_read_alike(
        self, rig: Rig, storage: Any
    ) -> None:
        member = await rig.member()
        video = await rig.post(starts_in=_days(1))
        await make_video(rig, video, prompt=json.dumps(scene_ids(5)))
        outbox = Outbox()
        job = await run_digest(rig, outbox, storage, [video.brand_id])
        assert job["status"] == "succeeded", job["error"]
        email = outbox.sent[0]
        note = (await landing(rig, video, member))["video_note"]
        assert note == NOTE
        assert email.html is not None
        assert note in email.html
        assert note in email.text
