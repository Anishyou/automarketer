"""Platform validation as review flags (FR-H8): check_variant runs Publisher.validate on the
route a new attempt would take, so review_check, post_generation and post_regeneration show the
platform's refusals as `platform_validation` block flags before scheduling.

Handlers run through a Worker with `publishers` given, the fake registry, storage and client, as
tests/integration/test_review.py does."""

import importlib
import json
import subprocess
import sys
import uuid
from collections import defaultdict
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import Settings
from app.providers.publishers.base import PostSpec
from app.providers.publishers.fake import FakePublisher
from tests.helpers import (
    API_ROOT,
    SeededPost,
    add_job,
    delete_asset,
    job_row,
    link_brand,
    make_worker,
    seed_post,
    set_dims,
    sql,
)
from tests.integration import test_review
from tests.integration.test_brand_safety_gate import PUB, Net
from tests.integration.test_calendar import Env, rows
from tests.integration.test_post_generation import Rig, add_slot, flag_keys, post_slot
from tests.integration.test_review import (
    approve,
    code,
    details,
    edit,
    ig,
    job_of,
    job_of_post,
    reject,
    retry,
    with_photo,
)

# The fixtures by name: pytest collects them from this module.
review_env = test_review.env
rig = test_review.rig

RECHECK_FLAG = {
    "level": "block",
    "code": "recheck_pending",
    "message": "Checking your changes. Try again in a moment.",
    "match": None,
}
NO_IMAGE = "Instagram needs an image."
STAND_IN_X = "x" * 11


def pv(message: str) -> dict[str, Any]:
    return {"level": "block", "code": "platform_validation", "message": message, "match": None}


class Boom(FakePublisher):
    """A publisher whose validate fails like an infrastructure error."""

    async def validate(self, spec: PostSpec) -> list[str]:
        raise RuntimeError("validate is down")


class Recorder(FakePublisher):
    """Appends every spec validate gets."""

    def __init__(self) -> None:
        super().__init__()
        self.specs: list[PostSpec] = []

    async def validate(self, spec: PostSpec) -> list[str]:
        self.specs.append(spec)
        return []


def everywhere(publisher: Any) -> dict[str, Any]:
    return dict.fromkeys(("instagram", "facebook", "gbp", "linkedin"), publisher)


def real_publishers(storage: Any) -> dict[str, Any]:
    """The fake-mode build_publishers: the AggregatorPublisher over the FakeAggregator."""
    built: dict[str, Any] = importlib.import_module("app.providers.publishers").build_publishers(
        Settings(_env_file=None), storage
    )
    return built


def aggregator_requests(publishers: dict[str, Any]) -> list[Any]:
    requests: list[Any] = publishers["instagram"].client.fake.requests
    return requests


def mod(name: str) -> Any:
    return importlib.import_module(name)


def links() -> Any:
    return mod("app.services.links")


def compose(platform: str, text: str, hashtags: list[str]) -> str:
    out: str = mod("app.services.post_generation").compose(platform, text, hashtags)
    return out


@pytest.fixture
async def env(review_env: Env) -> Env:
    """The review env with a brand profile and a saved strategy."""
    await test_review.ready(review_env)
    return review_env


def handlers(rig: Rig, http: Any, publishers: dict[str, Any]) -> dict[str, Any]:
    kw = {"registry": rig.registry, "storage": rig.storage, "client": http}
    return {
        name: partial(mod(f"app.workers.handlers.{name}").run, publishers=publishers, **kw)
        for name in ("review_check", "post_regeneration", "post_generation")
    }


def open_net() -> Net:
    """Every host resolves and every HEAD answers 200, so the gate adds no link flag."""
    return Net(hosts=defaultdict(lambda: [PUB], {"example.com": [PUB]}))


async def run_job(
    env: Env, rig: Rig, job_id: uuid.UUID, publishers: dict[str, Any]
) -> dict[str, Any]:
    """One worker pass over only this job; returns its row, whatever its status."""
    await sql(env.c.engine, "UPDATE jobs SET status = 'succeeded' WHERE status = 'queued'")
    await sql(env.c.engine, "UPDATE jobs SET status = 'queued' WHERE id = :i", i=job_id)
    async with open_net().client() as http:
        worker = make_worker(env.c.engine, handlers=handlers(rig, http, publishers))
        assert await worker.run_once() is True
    return await job_row(env.c.engine, job_id)


async def run_ok(
    env: Env, rig: Rig, job_id: uuid.UUID, publishers: dict[str, Any]
) -> dict[str, Any]:
    row = await run_job(env, rig, job_id, publishers)
    assert row["status"] == "succeeded", row["error"]
    return row


async def seed_review(
    env: Env,
    rig: Rig,
    *,
    flags: list[dict[str, Any]] | None = None,
    **kwargs: Any,
) -> SeededPost:
    """A needs_review post on the env's brand; `flags` default to a pending recheck."""
    kwargs.setdefault("flags", [RECHECK_FLAG] if flags is None else flags)
    return await seed_post(
        env.c.engine,
        env.c.workspace_id,
        brand_id=env.brand_id,
        status="needs_review",
        storage=rig.storage,
        **kwargs,
    )


async def variant_row(env: Env, s: SeededPost, platform: str = "instagram") -> dict[str, Any]:
    (row,) = await rows(
        env.c.engine, "SELECT * FROM post_variants WHERE id = :i", i=s.variants[platform]
    )
    return row


async def set_variant(env: Env, s: SeededPost, platform: str = "instagram", **values: Any) -> None:
    """Direct UPDATE of text, first_comment, link or hashtags."""
    for column, value in values.items():
        await sql(
            env.c.engine,
            f"UPDATE post_variants SET {column} = "  # noqa: S608
            + ("CAST(:v AS jsonb)" if column == "hashtags" else ":v")
            + " WHERE id = :i",
            v=json.dumps(value) if column == "hashtags" else value,
            i=s.variants[platform],
        )


async def queue_check(env: Env, s: SeededPost, platform: str = "instagram") -> uuid.UUID:
    """The variant waits for the gate again, and a review_check job waits for the post."""
    await sql(
        env.c.engine,
        "UPDATE post_variants SET review_flags = CAST(:f AS jsonb) WHERE id = :i",
        f=json.dumps([RECHECK_FLAG]),
        i=s.variants[platform],
    )
    job_id = await add_job(
        env.c.engine,
        env.c.workspace_id,
        "review_check",
        {"post_id": str(s.post_id), "version": 1},
        max_attempts=3,
    )
    await sql(
        env.c.engine, "UPDATE posts SET pending_job_id = :j WHERE id = :p", j=job_id, p=s.post_id
    )
    return job_id


async def short_link_count(env: Env, s: SeededPost) -> int:
    (row,) = await rows(
        env.c.engine, "SELECT count(*) AS n FROM short_links WHERE post_id = :p", p=s.post_id
    )
    return int(row["n"])


async def check(
    env: Env,
    rig: Rig,
    s: SeededPost,
    publishers: dict[str, Any],
    platform: str = "instagram",
) -> list[dict[str, Any]]:
    """Queues a check, runs it, and returns the variant's flags. Every run also proves AC 12's
    side-effect rules: no short link row and no stored rewrite."""
    before = await variant_row(env, s, platform)
    await run_ok(env, rig, await queue_check(env, s, platform), publishers)
    after = await variant_row(env, s, platform)
    for column in ("text", "first_comment", "link", "hashtags"):
        assert after[column] == before[column], column
    assert "/l/" + STAND_IN_X not in json.dumps(
        [after["text"], after["first_comment"], after["link"]]
    )
    assert await short_link_count(env, s) == 0
    flags: list[dict[str, Any]] = after["review_flags"]
    return flags


def platform_messages(flags: list[dict[str, Any]]) -> list[str]:
    return [f["message"] for f in flags if f["code"] == "platform_validation"]


def codes(flags: list[dict[str, Any]]) -> list[str]:
    return [f["code"] for f in flags]


def stand_in() -> str:
    return f"{links().origin()}/l/{STAND_IN_X}"


def fitted(platform: str, url: str, tags: list[str], target: int) -> str:
    """Text holding `url` once, whose published_length is exactly `target`; the padding has
    astral code points (emoji), which count once."""
    base = f"{url} "
    n = target - links().published_length(platform, base, tags)
    assert n >= 0
    text: str = base + "🍜" * (n // 2) + "a" * (n - n // 2)
    assert links().published_length(platform, text, tags) == target
    return text


LONG_URL = "https://nori.example/menu/" + "a" * 300
TAGS = ["ramen", "tonkotsu"]


class TestFR_H8:
    # Flags from each job

    async def test_fr_h8_review_1_review_check_adds_one_block_flag_per_problem(
        self, env: Env, rig: Rig
    ) -> None:
        s = await seed_review(env, rig)
        job = await queue_check(env, s)
        await run_ok(env, rig, job, {"instagram": FakePublisher(issues=["A", "B"])})
        flags = (await variant_row(env, s))["review_flags"]
        assert flags[-2:] == [pv("A"), pv("B")]
        assert "recheck_pending" not in codes(flags)
        (post,) = await rows(env.c.engine, "SELECT * FROM posts WHERE id = :i", i=s.post_id)
        assert post["pending_job_id"] is None

    async def test_fr_h8_review_1_identical_problems_are_not_deduplicated(
        self, env: Env, rig: Rig
    ) -> None:
        s = await seed_review(env, rig)
        flags = await check(env, rig, s, {"instagram": FakePublisher(issues=["A", "A"])})
        assert flags[-2:] == [pv("A"), pv("A")]

    async def test_fr_h8_review_2_generation_puts_the_flag_after_no_visual(
        self, env: Env, rig: Rig
    ) -> None:
        await sql(
            env.c.engine,
            "UPDATE workspaces SET ai_images = 'never' WHERE id = :w",
            w=env.c.workspace_id,
        )
        slot = await add_slot(env, "instagram")
        r = await post_slot(env, slot)
        assert r.status_code == 202, r.text
        await run_ok(
            env, rig, uuid.UUID(r.json()["job_id"]), {"instagram": FakePublisher(issues=["A"])}
        )
        (v,) = await rows(env.c.engine, "SELECT * FROM post_variants")
        assert codes(v["review_flags"])[-2:] == ["no_visual", "platform_validation"]
        assert v["review_flags"][-1] == pv("A")

    async def test_fr_h8_review_3_regeneration_carries_the_flag(self, env: Env, rig: Rig) -> None:
        post = await with_photo(env, rig)
        regen = job_of_post(await reject(env, post))
        await run_ok(env, rig, regen, {"instagram": FakePublisher(issues=["A"])})
        v = await test_review.variant(env, post)
        assert v["review_flags"][-1] == pv("A")

    async def test_fr_h8_review_4_clean_publisher_adds_no_flag(self, env: Env, rig: Rig) -> None:
        s = await seed_review(env, rig)
        flags = await check(env, rig, s, {"instagram": FakePublisher(issues=[])})
        assert "platform_validation" not in codes(flags)
        assert "recheck_pending" not in codes(flags)

    # Blocking and clearing

    async def test_fr_h8_review_5_blocks_approval_and_an_edit_clears_it(
        self, env: Env, rig: Rig
    ) -> None:
        post = await with_photo(env, rig, flags=[RECHECK_FLAG])
        job = await sql_pending_check(env, post)
        await run_ok(env, rig, job, {"instagram": FakePublisher(issues=["A", "B"])})
        r = await approve(env, post, 1)
        assert code(r) == (409, "post_blocked")
        assert "block:platform_validation" in details(r)["flags"]

        edited = job_of(await edit(env, post, ig(text="New words about ramen.")))
        await run_ok(env, rig, edited, {"instagram": FakePublisher(issues=[])})
        flags = (await test_review.variant(env, post))["review_flags"]
        assert "platform_validation" not in codes(flags)
        assert (await approve(env, post, 2)).status_code == 200

    async def test_fr_h8_review_6_retry_checks_a_platform_flag_again(
        self, env: Env, rig: Rig
    ) -> None:
        s = await seed_review(env, rig, flags=[pv("A")])
        r = await retry(env, s.post_id)
        job = job_of(r)
        row = await job_row(env.c.engine, job)
        assert (row["type"], row["max_attempts"]) == ("review_check", 3)
        assert flag_keys(await variant_row(env, s)) == ["block:recheck_pending"]
        await run_ok(env, rig, job, {"instagram": FakePublisher(issues=[])})
        assert "platform_validation" not in codes((await variant_row(env, s))["review_flags"])

    async def test_fr_h8_review_6_retry_with_the_real_publisher_after_a_disconnect(
        self, env: Env, rig: Rig
    ) -> None:
        publishers = real_publishers(rig.storage)
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id)
        s = await seed_review(env, rig, asset=False)
        flags = await check(env, rig, s, publishers)
        assert platform_messages(flags) == [NO_IMAGE]
        assert code(await approve(env, s.post_id, 1)) == (409, "post_blocked")
        await sql(env.c.engine, "UPDATE social_accounts SET disconnected_at = now()")
        job = job_of(await retry(env, s.post_id))
        await run_ok(env, rig, job, publishers)
        assert codes((await variant_row(env, s))["review_flags"]) == ["no_visual"]

    # The real AggregatorPublisher

    @pytest.mark.parametrize("state", ["connected", "never", "disconnected"])
    async def test_fr_h8_review_7_instagram_without_an_image_by_connection(
        self, state: str, env: Env, rig: Rig
    ) -> None:
        if state != "never":
            await link_brand(env.c.engine, env.c.workspace_id, env.brand_id)
        if state == "disconnected":
            await sql(env.c.engine, "UPDATE social_accounts SET disconnected_at = now()")
        s = await seed_review(env, rig, asset=False)
        flags = await check(env, rig, s, real_publishers(rig.storage))
        if state == "connected":
            assert codes(flags) == ["no_visual", "platform_validation"]
            assert platform_messages(flags) == [NO_IMAGE]
        else:
            assert codes(flags) == ["no_visual"]

    @pytest.mark.parametrize("connected", [True, False])
    async def test_fr_h8_typed_hashtags_over_instagrams_ten_block_unless_exported(
        self, connected: bool, env: Env, rig: Rig
    ) -> None:
        if connected:
            await link_brand(env.c.engine, env.c.workspace_id, env.brand_id)
        s = await seed_review(env, rig)
        typed = " ".join(f"#t{i}" for i in range(9))
        await set_variant(env, s, text=f"Lunch {typed}", hashtags=TAGS)
        flags = await check(env, rig, s, real_publishers(rig.storage))
        assert platform_messages(flags) == (
            [
                "Instagram takes at most 10 hashtags, counting those typed in the caption. "
                "This post has 11; remove 1."
            ]
            if connected
            else []
        )

    async def test_fr_h8_review_7_an_unlinked_linkedin_exports_and_has_no_platform_flag(
        self, env: Env, rig: Rig
    ) -> None:
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id)
        s = await seed_review(env, rig, platforms=("linkedin",), asset=False)
        flags = await check(env, rig, s, real_publishers(rig.storage), "linkedin")
        assert codes(flags) == ["no_visual"]

    # The spec built

    @pytest.mark.parametrize("platform", ["connected", "disconnected", "linkedin"])
    async def test_fr_h8_review_8_the_spec_is_built_from_the_variant_and_the_route(
        self, platform: str, env: Env, rig: Rig
    ) -> None:
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id)
        if platform == "disconnected":
            await sql(env.c.engine, "UPDATE social_accounts SET disconnected_at = now()")
        name = "linkedin" if platform == "linkedin" else "instagram"
        s = await seed_review(env, rig, platforms=(name,))
        url_a, url_b, url_c = (f"https://nori.example/{n}" for n in ("menu", "book", "shop"))
        await set_variant(
            env,
            s,
            name,
            text=f"Ramen at {url_a} today",
            first_comment=f"Book {url_b}!",
            link=url_c,
        )
        recorder = Recorder()
        await check(env, rig, s, everywhere(recorder), name)
        (spec,) = recorder.specs
        stand = stand_in()
        assert spec.caption == compose(name, f"Ramen at {stand} today", TAGS)
        assert spec.first_comment == f"Book {stand}!"
        assert spec.link == stand
        assert spec.route_fixed is True
        assert spec.post_id == spec.post_variant_id == uuid.UUID(int=0)
        assert spec.platform == name
        assert spec.workspace_id == env.c.workspace_id
        assert spec.brand_id == s.brand_id
        assert spec.alt_text == "A bowl of tonkotsu ramen"
        assert spec.ai_generated is False
        assert spec.scheduled_for == s.starts_at
        aspect = mod("app.services.post_generation").PLATFORM_RULES[name].aspect
        media_id = s.renditions.get(aspect, s.asset_id)
        assert spec.media is not None
        assert spec.media.key == mod("app.providers.storage.keys").asset_key(
            env.c.workspace_id, s.brand_id, media_id, "png"
        )
        if name == "instagram":
            assert media_id == s.renditions["4:5"]
        (stored,) = await rows(
            env.c.engine,
            "SELECT profile_key FROM aggregator_profiles WHERE brand_id = :b",
            b=s.brand_id,
        )
        if platform == "connected":
            assert spec.aggregator_profile_key == bytes(stored["profile_key"])
        else:
            assert spec.aggregator_profile_key is None

    # Lengths as sent

    @pytest.mark.parametrize(("target", "over"), [(2200, False), (2201, True)])
    async def test_fr_h8_review_9_instagram_length_is_measured_as_sent(
        self, target: int, over: bool, env: Env, rig: Rig
    ) -> None:
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id)
        s = await seed_review(env, rig)
        text = fitted("instagram", LONG_URL, TAGS, target)
        assert len(compose("instagram", text, TAGS)) > 2200  # only shortened does it fit
        await set_variant(env, s, text=text)
        publishers = real_publishers(rig.storage)
        flags = await check(env, rig, s, publishers)
        want = ["The Instagram caption is over 2200 characters."] if over else []
        assert platform_messages(flags) == want
        assert aggregator_requests(publishers) == []

    @pytest.mark.parametrize(("target", "over"), [(63206, False), (63207, True)])
    async def test_fr_h8_review_10_facebook_counts_the_shortened_link(
        self, target: int, over: bool, env: Env, rig: Rig
    ) -> None:
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id)
        s = await seed_review(env, rig, platforms=("facebook",))
        long_link = "https://nori.example/" + "b" * 300
        room = target - len(stand_in()) - 2 - len(compose("facebook", "", TAGS))
        text = "🍜" * (room // 2) + "a" * (room - room // 2)
        assert len(compose("facebook", text, TAGS)) + 2 + len(stand_in()) == target
        assert len(compose("facebook", text, TAGS)) + 2 + len(long_link) > target
        await set_variant(env, s, "facebook", text=text, link=long_link)
        flags = await check(env, rig, s, real_publishers(rig.storage), "facebook")
        want = ["The Facebook caption is over 63206 characters."] if over else []
        assert platform_messages(flags) == want

    async def test_fr_h8_review_10_gbp_link_is_not_part_of_the_text(
        self, env: Env, rig: Rig
    ) -> None:
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id)
        s = await seed_review(env, rig, platforms=("gbp",))
        text = "🍜" * 700 + "a" * 800
        assert len(text) == 1500
        await set_variant(env, s, "gbp", text=text, hashtags=[], link=LONG_URL)
        flags = await check(env, rig, s, real_publishers(rig.storage), "gbp")
        assert platform_messages(flags) == []

    # Media routes

    async def _overflowing(self, env: Env, rig: Rig, **seed: Any) -> SeededPost:
        """A connected Instagram variant whose caption is 2201 characters once shortened."""
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id)
        s = await seed_review(env, rig, **seed)
        await set_variant(env, s, text=fitted("instagram", LONG_URL, TAGS, 2201))
        return s

    async def test_fr_h8_review_11_a_rendition_that_breaks_the_rules_exports(
        self, env: Env, rig: Rig
    ) -> None:
        s = await self._overflowing(env, rig)
        publishers = real_publishers(rig.storage)
        await set_dims(env.c.engine, s.renditions["4:5"], 1000, 400)
        assert platform_messages(await check(env, rig, s, publishers)) == []
        await set_dims(env.c.engine, s.renditions["4:5"], 1000, 1250)
        assert platform_messages(await check(env, rig, s, publishers)) == [
            "The Instagram caption is over 2200 characters."
        ]

    async def test_fr_h8_review_11_the_rendition_is_used_not_the_original(
        self, env: Env, rig: Rig
    ) -> None:
        s = await self._overflowing(env, rig)
        await set_dims(env.c.engine, s.renditions["4:5"], 1000, 1250)
        await set_dims(env.c.engine, s.asset_id or uuid.uuid4(), 1000, 400)
        flags = await check(env, rig, s, real_publishers(rig.storage))
        assert platform_messages(flags) == ["The Instagram caption is over 2200 characters."]

    async def test_fr_h8_review_11_without_renditions_the_original_decides(
        self, env: Env, rig: Rig
    ) -> None:
        s = await self._overflowing(env, rig, renditions=())
        await set_dims(env.c.engine, s.asset_id or uuid.uuid4(), 1000, 400)
        flags = await check(env, rig, s, real_publishers(rig.storage))
        assert platform_messages(flags) == []

    async def test_fr_h8_review_11_a_deleted_original_needs_an_image(
        self, env: Env, rig: Rig
    ) -> None:
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id)
        s = await seed_review(env, rig)
        await delete_asset(env.c.engine, s.asset_id or uuid.uuid4())
        flags = await check(env, rig, s, real_publishers(rig.storage))
        assert NO_IMAGE in platform_messages(flags)

    # No side effects

    async def test_fr_h8_review_12_nothing_is_written_or_sent(self, env: Env, rig: Rig) -> None:
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id)
        s = await seed_review(env, rig)
        text = f"Ramen at {LONG_URL} today"
        await set_variant(
            env,
            s,
            text=text,
            first_comment="Book https://nori.example/book!",
            link="https://nori.example/shop",
        )
        before = await variant_row(env, s)
        publishers = real_publishers(rig.storage)
        await check(env, rig, s, publishers)
        after = await variant_row(env, s)
        assert (after["text"], after["first_comment"], after["link"]) == (
            text,
            "Book https://nori.example/book!",
            "https://nori.example/shop",
        )
        assert after["hashtags"] == before["hashtags"]
        assert await short_link_count(env, s) == 0
        assert aggregator_requests(publishers) == []

    # Failures and recovery

    async def test_fr_h8_review_14_a_failing_check_retries_then_recovers_through_retry(
        self, env: Env, rig: Rig
    ) -> None:
        s = await seed_review(env, rig)
        job = await queue_check(env, s)
        row = await run_job(env, rig, job, {"instagram": Boom()})
        assert (row["status"], row["attempts"]) == ("queued", 1)
        assert row["error"]
        flags = (await variant_row(env, s))["review_flags"]
        assert codes(flags) == ["recheck_pending"]
        assert rig.mod.calls == []
        assert rig.text.calls == []

        await sql(env.c.engine, "UPDATE jobs SET status = 'dead' WHERE id = :i", i=job)
        new = job_of(await retry(env, s.post_id))
        assert new != job
        assert (await job_row(env.c.engine, new))["type"] == "review_check"
        await run_ok(env, rig, new, {"instagram": FakePublisher()})
        assert "recheck_pending" not in codes((await variant_row(env, s))["review_flags"])

    async def test_fr_h8_review_15_a_failing_regeneration_dies_and_retry_regenerates(
        self, env: Env, rig: Rig
    ) -> None:
        post = await with_photo(env, rig)
        regen = job_of_post(await reject(env, post))
        before = await test_review.post_row(env, post)
        row = await run_job(env, rig, regen, {"instagram": Boom()})
        assert row["status"] == "dead"
        after = await test_review.post_row(env, post)
        assert (after["status"], after["version"]) == ("rejected", before["version"])

        new = job_of(await retry(env, post))
        assert new != regen
        assert (await job_row(env.c.engine, new))["type"] == "post_regeneration"
        await run_ok(env, rig, new, {"instagram": FakePublisher()})
        assert (await test_review.post_row(env, post))["status"] == "needs_review"

    async def test_fr_h8_review_16_a_failing_generation_writes_no_post(
        self, env: Env, rig: Rig
    ) -> None:
        slot = await add_slot(env, "instagram")
        r = await post_slot(env, slot)
        assert r.status_code == 202, r.text
        row = await run_job(env, rig, uuid.UUID(r.json()["job_id"]), {"instagram": Boom()})
        assert row["status"] == "dead"
        count = "SELECT count(*) AS n FROM posts WHERE slot_id = :s"
        assert (await rows(env.c.engine, count, s=slot))[0]["n"] == 0

        again = await add_job(
            env.c.engine,
            env.c.workspace_id,
            "post_generation",
            {"slot_id": str(slot)},
            max_attempts=1,
        )
        await run_ok(env, rig, again, {"instagram": FakePublisher()})
        assert (await rows(env.c.engine, count, s=slot))[0]["n"] == 1

    # The links helper, parity with what is sent (AC 13b)

    @pytest.mark.parametrize(
        ("text", "first_comment", "link"),
        [
            (
                "メニューはこちらhttps://ex.com/menu。ご予約を Book https://ex.com/book—it's quick",
                "Menu: https://ex.com/menu!",
                "https://ex.com/shop?a=1",
            ),
            (
                "Our menu: “https://ex.com/menu” See https://ex.com/menu… Ramen https://ex.com/m🍜",
                None,
                None,
            ),
            (
                "Read https://en.wikipedia.org/wiki/Foo_(bar) (see https://ex.com/a).",
                "Mail https://u:p@ex.com/ now",
                "https://u:p@ex.com/",
            ),
            (
                "Already http://localhost:5110/l/abcdefghijk and https://ex.com/a, https://ex.com/b",
                "Already http://localhost:5110/l/abcdefghijk",
                "http://localhost:5110/l/abcdefghijk",
            ),
        ],
    )
    async def test_fr_h8_review_13b_as_sent_equals_what_rewrite_sends(
        self, text: str, first_comment: str | None, link: str | None, env: Env, rig: Rig
    ) -> None:
        s = await seed_review(env, rig, asset=False)
        await set_variant(env, s, text=text, first_comment=first_comment, link=link)
        async with AsyncSession(env.c.engine) as db:
            v = await db.get(mod("app.domain.posts").PostVariant, s.variants["instagram"])
            sent = await links().rewrite(db, v, s.brand_id, s.starts_at, resend=False)
            await db.commit()
        stored = await rows(
            env.c.engine,
            "SELECT short_url FROM short_links WHERE post_variant_id = :v",
            v=s.variants["instagram"],
        )

        def swap(value: str | None) -> str | None:
            for row in stored:
                value = value and value.replace(row["short_url"], stand_in())
            return value

        swapped = tuple(swap(part) for part in sent)
        want = links().as_sent(text, first_comment, link)
        assert swapped == want
        assert [len(p or "") for p in swapped] == [len(p or "") for p in want]

    # Code and docs

    def test_fr_h8_review_17_the_code_is_reserved(self, tmp_path: Path) -> None:
        from tests.unit.test_compliance_rules import GOOD, write

        gate = mod("app.services.compliance.gate")
        assert "platform_validation" in gate.BUILT_IN
        bad = GOOD.replace("id: r_one", "id: platform_validation")
        with pytest.raises(ValueError, match="platform_validation"):
            gate.load_rules(write(tmp_path, bad))

    @pytest.mark.parametrize(
        "module",
        [
            "app.services.post_generation",
            "app.services.publishing",
            "app.services.review",
            "app.services.links",
            "app.services.social_accounts",
            "app.providers.publishers",
            "app.providers.publishers.aggregator",
            "app.workers.handlers",
        ],
    )
    def test_fr_h8_review_19_imports_in_a_fresh_interpreter(self, module: str) -> None:
        done = subprocess.run(  # noqa: S603 - fixed argv
            [sys.executable, "-c", f"import {module}"],
            cwd=API_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stderr

    def test_fr_h8_review_20_claude_md_documents_the_check(self) -> None:
        text = (API_ROOT.parents[1] / "CLAUDE.md").read_text(encoding="utf-8")
        for name in (
            "platform_validation",
            "publishing.route_for",
            "links.as_sent",
            "check_variant",
        ):
            assert name in text, name
        # The Review bullet, as sentences on one line (CLAUDE.md wraps them).
        review = " ".join(text.split("\n- Review (")[1].split("\n- ")[0].split())
        sentences = review.split(". ")

        def said(*names: str) -> bool:
            return any(all(n in s for n in names) for s in sentences)

        handlers = ("`post_generation`", "`review_check`", "`post_regeneration`", "`publishers`")
        assert said(*handlers), "the three handlers take publishers"
        assert said("`/retry`", "`platform_validation`"), "retry re-checks platform_validation"
        assert said("`post_generation.check_variant`", "`Publisher.validate`")


async def sql_pending_check(env: Env, post_id: uuid.UUID) -> uuid.UUID:
    """A review_check job for a post that already holds recheck_pending (version 1)."""
    job_id = await add_job(
        env.c.engine,
        env.c.workspace_id,
        "review_check",
        {"post_id": str(post_id), "version": 1},
        max_attempts=3,
    )
    await sql(
        env.c.engine, "UPDATE posts SET pending_job_id = :j WHERE id = :p", j=job_id, p=post_id
    )
    return job_id
