"""Three other captions or images for a post in review (FR-E6), and a rewrite as the reviewer asked
(FR-E8)."""

import json
import uuid
from functools import partial
from typing import Any

import pytest

from app.services import alternatives, post_generation
from app.workers.handlers import post_alternatives
from tests.helpers import job_row, make_worker, sql
from tests.integration.test_calendar import Env, rows
from tests.integration.test_carousel import base_of, carousel
from tests.integration.test_post_generation import Rig, add_asset, add_slot, go, variants
from tests.integration.test_review import (
    OLD_ALT,
    OLD_TEXT,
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
    post_row,
    ready,
    rig,
    run_jobs,
    undo,
    variant,
    with_photo,
)

__all__ = ["env", "rig"]


async def ask(env: Env, post: uuid.UUID, kind: str, platform: str = "instagram") -> Any:
    return await call(
        env, "POST", f"/v1/posts/{post}/alternatives", {"platform": platform, "kind": kind}
    )


async def offered(env: Env, post: uuid.UUID) -> list[dict[str, Any]]:
    r = await call(env, "GET", f"/v1/posts/{post}/alternatives")
    assert r.status_code == 200, r.text
    items: list[dict[str, Any]] = r.json()["items"]
    return items


async def make(env: Env, rig: Rig, post: uuid.UUID, kind: str) -> dict[str, Any]:
    """Asks for alternatives and runs the job; its row."""
    r = await ask(env, post, kind)
    assert r.status_code == 202, r.text
    await sql(
        env.c.engine,
        "UPDATE jobs SET status = 'succeeded' WHERE status = 'queued' AND id != :i",
        i=uuid.UUID(r.json()["job_id"]),
    )
    run = partial(post_alternatives.run, registry=rig.registry, storage=rig.storage)
    await make_worker(env.c.engine, handlers={"post_alternatives": run}).run_once()
    return await job_row(env.c.engine, uuid.UUID(r.json()["job_id"]))


async def rewrite(env: Env, post: uuid.UUID, feedback: str = "Shorter.", version: int = 1) -> Any:
    body = {"base_version": version, "feedback": feedback}
    return await call(env, "POST", f"/v1/posts/{post}/regenerate", body)


class TestCaptions:
    async def test_fr_e6_three_captions_are_offered_and_the_post_stays(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        row = await make(env, rig, post, "caption")
        assert (row["status"], row["result"]) == ("succeeded", {"outcome": "made", "count": 3})
        items = await offered(env, post)
        assert len({i["text"] for i in items}) == 3
        for i in items:
            assert (i["job_id"], i["kind"], i["platform"]) == (
                str(row["id"]),
                "caption",
                "instagram",
            )
            assert 3 <= len(i["hashtags"]) <= 5
            assert i["first_comment"]
            assert (i["asset_id"], i["chosen_at"]) == (None, None)
        assert (await variant(env, post))["text"] == OLD_TEXT
        assert ((await post_row(env, post))["version"], await events(env, post)) == (1, [])

    async def test_fr_e6_the_model_sees_the_post_and_what_it_offered_before(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        await make(env, rig, post, "caption")
        first = {i["text"] for i in await offered(env, post)}
        await make(env, rig, post, "caption")
        sent = rig.text.calls[-1]
        data = json.loads(sent["prompt"].removeprefix(post_generation.POST_PROMPT_HEADER))
        assert data["current"] == OLD_TEXT
        assert set(data["earlier"]) == first
        assert sent["system"] == alternatives.CAPTIONS_SYSTEM
        assert len(await offered(env, post)) == 6

    async def test_fr_e6_the_chosen_one_is_marked_and_the_others_stay(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        await make(env, rig, post, "caption")
        pick = (await offered(env, post))[1]
        changes = {k: pick[k] for k in ("text", "hashtags", "first_comment")}
        assert (await edit(env, post, ig(**changes))).status_code == 200
        items = await offered(env, post)
        assert [i["id"] for i in items if i["chosen_at"]] == [pick["id"]]
        assert len(items) == 3

    async def test_fr_e6_a_repeated_caption_fails_the_job_and_stores_nothing(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        await make(env, rig, post, "caption")
        await sql(
            env.c.engine,
            "UPDATE post_variants SET text = (SELECT text FROM post_alternatives LIMIT 1)",
        )
        row = await make(env, rig, post, "caption")
        assert (row["status"], row["error"]["code"]) == ("dead", "provider_invalid_output")
        assert len(await offered(env, post)) == 3


class TestImages:
    async def test_fr_e6_images_are_the_next_real_photos(self, env: Env, rig: Rig) -> None:
        await ready(env)
        post, shown = await carousel(env, rig, 3)
        others = [await photo(env, rig, alt=f"Other {i}") for i in range(4)]
        row = await make(env, rig, post, "image")
        assert row["result"] == {"outcome": "made", "count": 3}
        items = await offered(env, post)
        assert {i["asset_id"] for i in items} == {str(i) for i in others[1:]}
        assert not {i["asset_id"] for i in items} & {str(i) for i in shown}
        assert all(i["alt_text"].startswith("Other") and not i["ai_generated"] for i in items)
        # Asking again offers the rest, and then none.
        assert (await make(env, rig, post, "image"))["result"]["count"] == 1
        await sql(env.c.engine, "UPDATE workspaces SET ai_images = 'never'")
        assert (await make(env, rig, post, "image"))["result"] == {"outcome": "none", "count": 0}

        pick = items[0]
        assert (await edit(env, post, ig(asset_id=pick["asset_id"]))).status_code == 200
        assert [i["id"] for i in await offered(env, post) if i["chosen_at"]] == [pick["id"]]

    @pytest.mark.parametrize(
        ("ai_images", "photos", "made"),
        [
            ("never", 1, (1, 0)),
            ("fallback_only", 1, (1, 0)),
            ("fallback_only", 0, (0, 3)),
            ("allowed", 1, (1, 2)),
        ],
    )
    async def test_fr_e6_ai_images_follow_the_workspace(
        self, env: Env, rig: Rig, ai_images: str, photos: int, made: tuple[int, int]
    ) -> None:
        await ready(env)
        await sql(env.c.engine, "UPDATE workspaces SET ai_images = :a", a=ai_images)
        post = await with_photo(env, rig)
        for _ in range(photos):
            await photo(env, rig)
        await make(env, rig, post, "image")
        ai = [i["ai_generated"] for i in await offered(env, post)]
        assert (ai.count(False), ai.count(True)) == made

    async def test_fr_e6_a_deleted_photo_is_no_longer_offered(self, env: Env, rig: Rig) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        other = await photo(env, rig)
        await make(env, rig, post, "image")
        assert [i["asset_id"] for i in await offered(env, post)] == [str(other)]
        await call(env, "DELETE", f"/v1/assets/{other}")
        assert await offered(env, post) == []


class TestAsking:
    async def test_fr_e6_two_clicks_share_one_job(self, env: Env, rig: Rig) -> None:
        post = await with_photo(env, rig)
        first, again = await ask(env, post, "caption"), await ask(env, post, "caption")
        assert first.json()["job_id"] == again.json()["job_id"]
        assert (await ask(env, post, "image")).json()["job_id"] != first.json()["job_id"]

    async def test_fr_e6_refusals(self, env: Env, rig: Rig) -> None:
        post = await with_photo(env, rig)
        assert code(await ask(env, post, "caption", "facebook")) == (422, "variant_not_found")
        approved = await make_post(env, status="approved", days=5)
        assert code(await ask(env, approved, "caption")) == (409, "post_not_in_review")
        viewer = await env.c.sign_in("viewer")
        body = {"platform": "instagram", "kind": "caption"}
        r = await call(env, "POST", f"/v1/posts/{post}/alternatives", body, viewer)
        assert r.status_code == 403

    async def test_fr_e6_a_post_approved_meanwhile_gets_none(self, env: Env, rig: Rig) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        r = await ask(env, post, "caption")
        assert (await approve(env, post)).status_code == 200
        run = partial(post_alternatives.run, registry=rig.registry, storage=rig.storage)
        await make_worker(env.c.engine, handlers={"post_alternatives": run}).run_once()
        row = await job_row(env.c.engine, uuid.UUID(r.json()["job_id"]))
        assert row["result"] == {"outcome": "skipped"}
        assert rig.text.calls == []


class TestRewrite:
    async def test_fr_e8_the_feedback_reaches_the_model_and_the_photos_stay(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        post, photos = await carousel(env, rig, 3)
        await photo(env, rig, source="owner")  # what a reject would pick next
        r = await rewrite(env, post, "Shorter, and mention the counter.")
        assert (r.status_code, r.json()["status"]) == (200, "rejected")
        (row,) = await run_jobs(env, rig, await pending(env, post))
        assert row["result"]["outcome"] == "regenerated"
        (sent,) = [c for c in rig.text.calls if c["output"] == "PostCopy"]
        data = json.loads(sent["prompt"].removeprefix(post_generation.POST_PROMPT_HEADER))
        assert data["changes"] == {
            "asked": "Shorter, and mention the counter.",
            "current": OLD_TEXT,
        }
        assert "rejected" not in data
        v = await variant(env, post)
        assert [await base_of(env, v["asset_id"]), *v["slides"]] == [str(p) for p in photos]
        assert (v["alt_text"], v["visual_reason"]) == (OLD_ALT, "Real photo.")
        assert v["text"] != OLD_TEXT
        asked, done = await events(env, post)
        assert (asked["kind"], asked["note"]) == ("regenerate", "Shorter, and mention the counter.")
        assert (asked["actor_id"] is None, asked["reasons"], done["kind"]) == (
            False,
            None,
            "regenerated",
        )

    async def test_fr_e8_an_ai_image_stays_and_none_is_made(self, env: Env, rig: Rig) -> None:
        await ready(env)
        made = await photo(env, rig, source="generated", alt=OLD_ALT)
        post = await make_post(env, asset_id=made, source="generated")
        await rewrite(env, post)
        await run_jobs(env, rig, await pending(env, post))
        v = await variant(env, post)
        assert await base_of(env, v["asset_id"]) == str(made)
        assert (v["visual_source"], v["ai_generated"]) == ("generated", True)
        n = await rows(
            env.c.engine,
            "SELECT id FROM assets WHERE source = 'generated' AND parent_id IS NULL",
        )
        assert len(n) == 1

    async def test_fr_e8_a_photo_that_is_gone_is_replaced(self, env: Env, rig: Rig) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        old = (await variant(env, post))["asset_id"]
        await call(env, "DELETE", f"/v1/assets/{old}")
        other = await photo(env, rig)
        await rewrite(env, post)
        await run_jobs(env, rig, await pending(env, post))
        assert await base_of(env, (await variant(env, post))["asset_id"]) == str(other)

    async def test_fr_e8_it_can_be_undone_until_the_new_version(self, env: Env, rig: Rig) -> None:
        await ready(env)
        post = await with_photo(env, rig)
        await rewrite(env, post)
        job = await pending(env, post)
        assert (await undo(env, post)).status_code == 200
        (row,) = await run_jobs(env, rig, job)
        assert row["result"] == {"outcome": "skipped"}
        assert (await variant(env, post))["text"] == OLD_TEXT

    async def test_fr_e8_refusals(self, env: Env, rig: Rig) -> None:
        post = await with_photo(env, rig)
        assert (await rewrite(env, post, "  ")).status_code == 422
        assert (await rewrite(env, post, "x" * 1001)).status_code == 422
        assert code(await rewrite(env, post, version=2)) == (409, "post_version_conflict")
        assert (await rewrite(env, post)).status_code == 200
        assert code(await rewrite(env, post, version=2)) == (409, "post_not_in_review")

    async def test_fr_e8_a_video_is_rendered_again_from_the_new_text(
        self, env: Env, rig: Rig
    ) -> None:
        await ready(env)
        for _ in range(4):
            await add_asset(env, rig)
        await go(env, rig, await add_slot(env, fmt="video"))
        (v,) = await variants(env)
        await sql(env.c.engine, "UPDATE posts SET status = 'needs_review', pending_job_id = NULL")
        await sql(
            env.c.engine,
            "UPDATE assets SET type = 'video', provider = 'video_render', model = 'slideshow',"
            " prompt_used = '[]' WHERE id = :i",
            i=v["asset_id"],
        )
        await rewrite(env, v["post_id"])
        await run_jobs(env, rig, await pending(env, v["post_id"]))
        assert (await post_row(env, v["post_id"]))["status"] == "generating"
