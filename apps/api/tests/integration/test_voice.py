"""Instagram voice import (FR-N3): the partner's history call, the readings, the job, the profile
draft it leaves, its use in post writing, and the routes."""

import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from functools import partial
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.settings import get_settings
from app.domain.voice import VoicePost, VoiceReading
from app.providers.aggregator import AggregatorClient, AggregatorError, build_aggregator
from app.providers.text.base import ProviderError
from app.providers.text.fake import CANNED
from app.services import brands, post_generation, voice
from app.workers.handlers import voice_import, voice_samples
from tests.conftest import Committed
from tests.helpers import as_, client_for, job_row, link_brand, make_app, make_worker, sql
from tests.integration.test_brand_profile import profile, registry_for, seed
from tests.integration.test_crawl_job import make_brand
from tests.unit.test_aggregator import client, load


def post(caption: str, likes: int | None = None, **changes: Any) -> VoicePost:
    return VoicePost(caption=caption, likes=likes, comments=None, **{"excluded": False, **changes})


def analysis(**changes: Any) -> voice.VoiceAnalysis:
    data = json.loads(CANNED["VoiceAnalysis"])  # type: ignore[arg-type]
    return voice.VoiceAnalysis.model_validate(data | changes)


def wire(i: int, caption: str, **changes: Any) -> dict[str, Any]:
    return {
        "id": f"ig-{i}",
        "post": caption,
        "postUrl": f"https://www.instagram.com/p/{i}/",
        "created": f"2026-10-{20 - i:02}T11:00:00Z",
        "likeCount": 10,
        "commentsCount": 1,
        **changes,
    }


class TestPartner:
    async def test_fr_n3_the_latest_posts_are_read_and_odd_values_dropped(self) -> None:
        fixture = load("history_instagram")
        body = fixture["response"]["json"]
        seen: list[httpx.Request] = []

        def answer(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json=body)

        got = await client(answer).recent_posts(**fixture["args"])
        want = fixture["expect"]["result"]
        assert [
            vars(p) | {"posted_at": p.posted_at and p.posted_at.isoformat()} for p in got
        ] == want
        (request,) = seen
        assert (request.method, request.url.path) == ("GET", fixture["request"]["path"])
        assert request.url.params["limit"] == "50"
        assert request.headers["profile-key"] == "test-profile-key"

    @pytest.mark.parametrize(
        ("answer", "code", "retryable"),
        [
            (httpx.Response(401), "aggregator_auth", True),
            (httpx.Response(429), "rate_limited", True),
            (httpx.Response(503), "aggregator_unavailable", True),
            (httpx.ReadTimeout("slow"), "aggregator_unavailable", True),
            (httpx.Response(200, text="<html>"), "aggregator_unavailable", True),
            (httpx.Response(200, json={"status": "success"}), "aggregator_unavailable", True),
            (
                httpx.Response(400, json={"errors": [{"code": 156}]}),
                "account_disconnected",
                False,
            ),
            (httpx.Response(404, json={}), "posts_unavailable", False),
        ],
    )
    async def test_fr_n3_a_failed_read_says_whether_to_try_again(
        self, answer: Any, code: str, retryable: bool
    ) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if isinstance(answer, Exception):
                raise answer
            return answer  # type: ignore[no-any-return]

        with pytest.raises(AggregatorError) as caught:
            await client(handler).recent_posts("test-profile-key", "instagram")
        assert (caught.value.code, caught.value.retryable) == (code, retryable)


class TestReading:
    def test_fr_n3_habits_are_counted(self) -> None:
        posts = [
            post("Broth 🍜🍜 #Ramen #nori", 10),
            post("👩‍🍳 at work 🇯🇵 #ramen", 30),
            post("Closed on Monday #once", None),
        ]
        reading = voice.read(posts, analysis(themes=[]))
        assert reading.emoji == "often"
        assert reading.emojis == ["🍜", "👩‍🍳", "🇯🇵"]
        assert reading.hashtags == ["#Ramen", "#nori", "#once"]
        assert reading.typical_length == 21  # the median of 21, 20 and 22
        assert reading.posts == 3

    def test_fr_n3_a_tag_used_once_is_no_habit(self) -> None:
        posts = [
            post("#a #b #c #d #12 https://x.example/p#menu it&#39;s"),
            post("#a and more"),
            post("plain ©"),
        ]
        reading = voice.read(posts, analysis())
        assert (reading.hashtags, reading.emoji) == (["#a"], "rarely")

    def test_fr_n3_themes_are_ranked_by_what_they_got(self) -> None:
        posts = [post("a", 10), post("b", 50), post("c", 20), post("d", None)]
        themes = [
            {"name": "Quiet", "posts": [1, 1, 99, 0, -1]},
            {"name": "Best\n one", "posts": [2, 3]},
            {"name": "Unknown", "posts": [4]},
            {"name": "Invented", "posts": [40]},
        ]
        reading = voice.read(posts, analysis(themes=themes))
        assert [t.model_dump() for t in reading.themes] == [
            {"name": "Best one", "posts": 2, "engagement": 35.0},
            {"name": "Quiet", "posts": 1, "engagement": 10.0},
            {"name": "Unknown", "posts": 1, "engagement": None},
        ]

    def test_fr_n3_examples_are_the_best_posts_that_count(self) -> None:
        posts = [post("a", 1), post("", 99), post("b", 80, excluded=True), post("c", 5), post("d")]
        assert [p.caption for p in voice.examples(posts)] == ["c", "a", "d"]


class Rig:
    def __init__(self, c: Committed, brand_id: uuid.UUID, key: str) -> None:
        self.c, self.brand_id, self.key = c, brand_id, key
        self.aggregator: AggregatorClient = build_aggregator(get_settings())
        assert self.aggregator.fake is not None
        self.fake = self.aggregator.fake

    async def request(self) -> uuid.UUID:
        async with AsyncSession(self.c.engine, expire_on_commit=False) as db:
            return (await voice.request(db, self.c.workspace_id, self.brand_id)).id

    async def learn(self, *script: Any) -> tuple[dict[str, Any], Any]:
        """Requests an import and runs it once: its job row and the fake text provider."""
        job_id = await self.request()
        registry, fake = registry_for(self.c.engine, *script)
        run = partial(voice_import.run, registry=registry, aggregator=self.aggregator)
        await make_worker(self.c.engine, handlers={"voice_import": run}).run_once()
        return await job_row(self.c.engine, job_id), fake

    async def posts(self) -> list[VoicePost]:
        async with AsyncSession(self.c.engine, expire_on_commit=False) as db:
            return await voice.posts(db, self.c.workspace_id, self.brand_id)

    async def draft(self) -> dict[str, Any] | None:
        async with self.c.engine.connect() as conn:
            row = (
                await conn.execute(
                    text(
                        "SELECT fields, edited, note FROM brand_profile_versions"
                        " WHERE brand_id = :b AND version IS NULL"
                    ),
                    {"b": self.brand_id},
                )
            ).one_or_none()
            return None if row is None else dict(row._mapping)


@pytest.fixture
async def rig(committed: Committed) -> Rig:
    brand_id = await make_brand(committed.engine, committed.workspace_id, "https://example.com/")
    await seed(committed, brand_id, profile())
    key = await link_brand(committed.engine, committed.workspace_id, brand_id, ("instagram",))
    return Rig(committed, brand_id, key)


class TestImport:
    async def test_fr_n3_an_import_stores_the_posts_and_suggests_the_tone_and_hashtags(
        self, rig: Rig
    ) -> None:
        job, text_provider = await rig.learn()
        assert (job["status"], job["result"]) == ("succeeded", {"outcome": "draft"})
        posts = await rig.posts()
        assert len(posts) == 5
        assert posts[0].posted_at == datetime(2026, 10, 20, 11, tzinfo=UTC)
        (call,) = text_provider.calls
        assert "Broth on since 5am" in call["prompt"]

        draft = await rig.draft()
        assert draft is not None and draft["note"] == "From your Instagram posts"
        tone = draft["fields"]["tone"]
        assert tone["value"]["words"] == ["warm", "plain-spoken", "proud"]
        assert tone["evidence"]["url"] == posts[0].url
        assert tone["evidence"]["snippet"] == posts[0].caption
        assert draft["fields"]["hashtags"]["value"] == [
            "#norikitchen",
            "#ramen",
            "#gyoza",
            "#handrolls",
        ]
        assert draft["fields"]["name"] == profile()["name"]  # the rest is as it was

        async with AsyncSession(rig.c.engine) as db:
            row = await voice.profile(db, rig.c.workspace_id, rig.brand_id)
        assert row is not None
        reading = VoiceReading.model_validate(row.reading)
        assert reading.themes[0].name == "The team at work"
        assert reading.posts == 5

    async def test_fr_n3_what_the_user_wrote_is_never_suggested_away(self, rig: Rig) -> None:
        await sql(
            rig.c.engine,
            """UPDATE brand_profile_versions SET edited = '["tone", "hashtags"]'""",
        )
        job, _ = await rig.learn()
        assert job["result"] == {"outcome": "unchanged"}
        assert await rig.draft() is None

    async def test_fr_n3_a_second_import_keeps_exclusions_and_drops_old_posts(
        self, rig: Rig
    ) -> None:
        rig.fake.history[rig.key] = [wire(i, f"Caption {i}") for i in range(4)]
        await rig.learn()
        first = await rig.posts()
        async with AsyncSession(rig.c.engine) as db:
            await voice.set_excluded(db, first[1].id, True)
        await sql(rig.c.engine, "DELETE FROM brand_profile_versions WHERE version IS NULL")
        rig.fake.history[rig.key] = [
            wire(0, "Caption 0", likeCount=77),
            wire(1, "Caption 1"),
            wire(2, "Caption 2"),
            wire(5, "Caption 5"),
        ]
        job, text_provider = await rig.learn()
        assert job["status"] == "succeeded", job["error"]
        again = await rig.posts()
        assert [(p.caption, p.excluded) for p in again] == [
            ("Caption 0", False),
            ("Caption 1", True),
            ("Caption 2", False),
            ("Caption 5", False),
        ]
        assert again[0].id == first[0].id and again[0].likes == 77
        assert "Caption 1" not in text_provider.calls[0]["prompt"]

    async def test_fr_n3_too_few_posts_left_ends_the_old_voice(self, rig: Rig) -> None:
        await rig.learn()
        await sql(rig.c.engine, "DELETE FROM brand_profile_versions WHERE version IS NULL")
        async with AsyncSession(rig.c.engine) as db:
            for p in (await rig.posts())[:3]:
                await voice.set_excluded(db, p.id, True)
        job, _ = await rig.learn()
        assert job["result"] == {"outcome": "too_few_posts"}
        async with AsyncSession(rig.c.engine) as db:
            assert await voice.for_prompt(db, rig.c.workspace_id, rig.brand_id) is None
        assert [p.excluded for p in await rig.posts()] == [True, True, True, False, False]

    async def test_fr_n3_an_empty_answer_forgets_nothing(self, rig: Rig) -> None:
        await rig.learn()
        await sql(rig.c.engine, "DELETE FROM brand_profile_versions WHERE version IS NULL")
        rig.fake.history[rig.key] = []
        await rig.learn()
        assert len(await rig.posts()) == 5
        async with AsyncSession(rig.c.engine) as db:
            assert await voice.for_prompt(db, rig.c.workspace_id, rig.brand_id) is not None

    async def test_fr_n3_a_post_without_an_address_still_gives_evidence(self, rig: Rig) -> None:
        rig.fake.history[rig.key] = [wire(i, f"No {i} #ramen", postUrl=None) for i in range(4)]
        await rig.learn()
        draft = await rig.draft()
        assert draft is not None
        for name in ("tone", "hashtags"):
            assert draft["fields"][name]["evidence"]["url"] == "https://www.instagram.com/nori/"

    async def test_fr_n3_an_import_and_a_recrawl_never_run_together(self, rig: Rig) -> None:
        async with AsyncSession(rig.c.engine) as db:
            await brands.recrawl(db, rig.c.workspace_id, rig.brand_id)
        with pytest.raises(AppError) as caught:
            await rig.request()
        assert (caught.value.code, caught.value.status) == ("profile_busy", 409)
        await sql(rig.c.engine, "DELETE FROM jobs")
        await rig.request()
        async with AsyncSession(rig.c.engine) as db:
            with pytest.raises(AppError) as caught:
                await brands.recrawl(db, rig.c.workspace_id, rig.brand_id)
        assert caught.value.code == "profile_busy"

    @pytest.mark.parametrize("history", [[], [wire(0, "One"), wire(1, "Two"), wire(2, "")]])
    async def test_fr_n3_too_few_posts_say_nothing_about_a_voice(
        self, rig: Rig, history: list[dict[str, Any]]
    ) -> None:
        rig.fake.history[rig.key] = history
        job, text_provider = await rig.learn()
        assert job["result"] == {"outcome": "too_few_posts"}
        assert text_provider.calls == []
        assert await rig.draft() is None

    async def test_fr_n3_a_busy_partner_is_tried_again_and_a_lost_connection_is_not(
        self, rig: Rig
    ) -> None:
        rig.fake.fail_next = [httpx.Response(503)]
        job, _ = await rig.learn()
        assert (job["status"], job["error"]["code"]) == ("queued", "aggregator_unavailable")
        await sql(rig.c.engine, "DELETE FROM jobs")
        rig.fake.linked[rig.key] = {}
        job, _ = await rig.learn()
        assert job["result"] == {"outcome": "failed", "code": "account_disconnected"}

    async def test_nfr_r1_a_run_after_the_result_was_saved_changes_nothing(self, rig: Rig) -> None:
        job, _ = await rig.learn()
        before = await rig.draft()
        await sql(
            rig.c.engine,
            "UPDATE jobs SET status = 'queued', run_after = now(), result = NULL WHERE id = :i",
            i=job["id"],
        )
        registry, text_provider = registry_for(rig.c.engine)
        run = partial(voice_import.run, registry=registry, aggregator=rig.aggregator)
        await make_worker(rig.c.engine, handlers={"voice_import": run}).run_once()
        assert (await job_row(rig.c.engine, job["id"]))["result"] == {"outcome": "draft"}
        assert text_provider.calls == []
        assert await rig.draft() == before

    async def test_fr_n3_a_model_failure_keeps_the_earlier_reading(self, rig: Rig) -> None:
        job, _ = await rig.learn(ProviderError("boom", retryable=True))
        assert job["status"] == "queued"
        assert await rig.draft() is None

    async def test_fr_n3_a_draft_that_arrived_meanwhile_is_kept(self, rig: Rig) -> None:
        job_id = await rig.request()
        await seed(rig.c, rig.brand_id, profile(tagline="From the website"), version=None)
        registry, _ = registry_for(rig.c.engine)
        run = partial(voice_import.run, registry=registry, aggregator=rig.aggregator)
        await make_worker(rig.c.engine, handlers={"voice_import": run}).run_once()
        assert (await job_row(rig.c.engine, job_id))["status"] == "succeeded"
        draft = await rig.draft()
        assert draft is not None
        assert draft["fields"]["tagline"]["value"] == "From the website"
        assert draft["fields"]["tone"]["value"]["words"][1] == "plain-spoken"

    async def test_fr_n3_writing_gets_the_voice_and_the_best_posts(self, rig: Rig) -> None:
        async with AsyncSession(rig.c.engine) as db:
            assert await voice.for_prompt(db, rig.c.workspace_id, rig.brand_id) is None
        await rig.learn()
        async with AsyncSession(rig.c.engine) as db:
            found = await voice.for_prompt(db, rig.c.workspace_id, rig.brand_id)
        assert found is not None
        assert found["best_themes"][0] == "The team at work"
        assert found["examples"][0].startswith("Meet Aiko")
        assert found["emoji"] == "often"
        assert "voice" in post_generation.POST_SYSTEM


@pytest.fixture
async def http(rig: Rig, migrated_database_url: str) -> AsyncIterator[AsyncClient]:
    async with client_for(make_app(database_url=migrated_database_url)) as opened:
        yield opened


def code(response: httpx.Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


class TestRoutes:
    async def test_fr_n3_import_look_and_exclude(self, rig: Rig, http: AsyncClient) -> None:
        headers = as_(await rig.c.sign_in("editor"))
        url = f"/v1/brands/{rig.brand_id}/voice"
        assert (await http.get(url, headers=headers)).json() == {
            "connected": True,
            "job_id": None,
            "learned_at": None,
            "reading": None,
            "examples": [],
            "posts": [],
            "example": None,
        }
        r = await http.post(f"{url}/import", headers=headers)
        assert r.status_code == 202
        again = await http.post(f"{url}/import", headers=headers)
        assert again.json() == r.json()  # one at a time
        assert (await http.get(url, headers=headers)).json()["job_id"] == r.json()["job_id"]
        registry, _ = registry_for(rig.c.engine)
        run = partial(voice_import.run, registry=registry, aggregator=rig.aggregator)
        await make_worker(rig.c.engine, handlers={"voice_import": run}).run_once()

        found = (await http.get(url, headers=headers)).json()
        assert (found["job_id"], len(found["posts"])) == (None, 5)
        assert found["reading"]["words"] == ["warm", "plain-spoken", "proud"]
        best = found["examples"][0]
        r = await http.patch(f"/v1/voice-posts/{best}", json={"excluded": True}, headers=headers)
        assert (r.status_code, r.json()["excluded"]) == (200, True)
        assert best not in (await http.get(url, headers=headers)).json()["examples"]
        assert code(await http.post(f"{url}/import", headers=headers)) == (409, "draft_pending")

    async def test_fr_n3_without_instagram_there_is_nothing_to_import(
        self, rig: Rig, http: AsyncClient
    ) -> None:
        headers = as_(await rig.c.sign_in("editor"))
        await sql(rig.c.engine, "UPDATE social_accounts SET disconnected_at = now()")
        url = f"/v1/brands/{rig.brand_id}/voice"
        assert (await http.get(url, headers=headers)).json()["connected"] is False
        r = await http.post(f"{url}/import", headers=headers)
        assert code(r) == (409, "instagram_not_connected")

    async def test_fr_a3_a_viewer_can_look_only(self, rig: Rig, http: AsyncClient) -> None:
        headers = as_(await rig.c.sign_in("viewer"))
        url = f"/v1/brands/{rig.brand_id}/voice"
        assert (await http.get(url, headers=headers)).status_code == 200
        assert code(await http.post(f"{url}/import", headers=headers)) == (403, "forbidden")


class TestCalibration:
    """FR-N4: one idea in three tones; the picked caption becomes an example for the writer."""

    async def _run(self, rig: Rig, job_id: str, *script: Any) -> tuple[dict[str, Any], Any]:
        registry, fake = registry_for(rig.c.engine, *script)
        run = partial(voice_samples.run, registry=registry)
        await make_worker(rig.c.engine, handlers={"voice_samples": run}).run_once()
        return await job_row(rig.c.engine, uuid.UUID(job_id)), fake

    async def test_fr_n4_three_tones_then_the_pick_is_an_example(
        self, rig: Rig, http: AsyncClient
    ) -> None:
        headers = as_(await rig.c.sign_in("editor"))
        brand = f"/v1/brands/{rig.brand_id}"
        r = await http.post(f"{brand}/voice/samples", headers=headers)
        assert r.status_code == 202
        again = await http.post(f"{brand}/voice/samples", headers=headers)
        assert again.json() == r.json()  # one at a time
        job, text_provider = await self._run(rig, r.json()["job_id"])
        assert job["status"] == "succeeded", job["error"]
        assert [c["tone"] for c in job["result"]["captions"]] == [
            "Warm",
            "Playful",
            "Matter-of-fact",
        ]
        assert profile()["name"]["value"] in text_provider.calls[0]["prompt"]

        picked = job["result"]["captions"][1]["caption"] + "\nSee you at noon."
        r = await http.patch(brand, json={"voice_example": f" {picked} "}, headers=headers)
        assert (r.status_code, r.json()["voice_example"]) == (200, picked)
        assert (await http.get(f"{brand}/voice", headers=headers)).json()["example"] == picked
        async with AsyncSession(rig.c.engine) as db:
            assert await voice.for_prompt(db, rig.c.workspace_id, rig.brand_id) == {
                "examples": [picked]
            }
        await rig.learn()  # what Instagram teaches comes on top, after the pick
        async with AsyncSession(rig.c.engine) as db:
            found = await voice.for_prompt(db, rig.c.workspace_id, rig.brand_id)
        assert found is not None
        assert (found["examples"][0], len(found["examples"])) == (picked, 4)

        r = await http.patch(brand, json={"voice_example": None}, headers=headers)
        assert r.json()["voice_example"] is None

    @pytest.mark.parametrize("value", ["", "  \n", "a\x00b", "x" * 1001, 5])
    async def test_fr_n4_a_bad_example_is_422(
        self, rig: Rig, http: AsyncClient, value: Any
    ) -> None:
        headers = as_(await rig.c.sign_in("editor"))
        r = await http.patch(
            f"/v1/brands/{rig.brand_id}", json={"voice_example": value}, headers=headers
        )
        assert r.status_code == 422

    async def test_fr_n4_what_the_model_writes_is_cleaned_and_a_failure_is_final(
        self, rig: Rig
    ) -> None:
        async def run(*script: Any) -> dict[str, Any]:
            async with AsyncSession(rig.c.engine, expire_on_commit=False) as db:
                job = await voice.request_samples(db, rig.c.workspace_id, rig.brand_id)
            return (await self._run(rig, str(job.id), *script))[0]

        odd = {"tone": "War\x00m\n", "caption": "One\x00\nTwo 👩\u200d🍳 " + "x" * 900}
        rest = [{"tone": "Dry", "caption": c} for c in ("Two", "Three")]
        job = await run(json.dumps({"idea": "An\tidea", "captions": [odd, *rest]}))
        assert job["result"]["idea"] == "An idea"
        (first, *_) = job["result"]["captions"]
        assert first["tone"] == "War m"
        assert first["caption"].startswith("One\nTwo 👩\u200d🍳 x")
        assert len(first["caption"]) == 600
        assert (await run(ProviderError("boom", retryable=True)))["status"] == "dead"
        twice = json.dumps({"idea": "Two", "captions": [*rest, rest[0]]})
        assert (await run(twice))["status"] == "dead"

    async def test_fr_n4_three_others_come_from_another_idea(self, rig: Rig) -> None:
        for previous in (False, True):
            async with AsyncSession(rig.c.engine, expire_on_commit=False) as db:
                job = await voice.request_samples(db, rig.c.workspace_id, rig.brand_id)
            row, text_provider = await self._run(rig, str(job.id))
            sent = f'"previous_idea": "{row["result"]["idea"]}"'
            assert (sent in text_provider.calls[0]["prompt"]) is previous

    async def test_fr_n4_without_a_profile_there_is_nothing_to_write_from(
        self, rig: Rig, http: AsyncClient
    ) -> None:
        headers = as_(await rig.c.sign_in("editor"))
        await sql(rig.c.engine, "DELETE FROM brand_profile_versions")
        r = await http.post(f"/v1/brands/{rig.brand_id}/voice/samples", headers=headers)
        assert r.status_code == 404
