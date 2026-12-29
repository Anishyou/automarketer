"""Weekly learnings (FR-I5): the tick's step, the job, the prompts they go into, and the routes.
Posts and metrics come from test_insights: NOW is Monday 2026-03-02 12:30 in Pacific/Auckland."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.learnings import LIMIT, Learning
from app.services import learnings, post_generation, weekly_learnings
from app.services.strategy import calendar
from app.workers.handlers import weekly_learnings as handler
from tests.conftest import Committed
from tests.helpers import as_, job_row, make_worker, sql
from tests.integration import test_analytics, test_calendar
from tests.integration.test_analytics import NOW, TZ, add_brand, add_post, error_code, rows
from tests.integration.test_brand_profile import registry_for
from tests.integration.test_calendar import Env
from tests.integration.test_insights import add_photo, measured, show
from tests.unit.test_post_generation import prompt_inputs

web = test_analytics.web
other_workspace = test_analytics.other_workspace
env = test_calendar.env

MONDAY = datetime(2026, 3, 8, 17, tzinfo=UTC)  # 06:00 on 9 March in Auckland


def answer(*items: tuple[str, list[int], str | None]) -> str:
    return json.dumps(
        {
            "learnings": [
                {"text": t, "evidence": f"Why: {t}", "posts": posts, "metric": metric}
                for t, posts, metric in items
            ]
        }
    )


async def run(c: Committed, brand: uuid.UUID, *script: str) -> tuple[dict[str, Any], Any]:
    queue = make_worker(c.engine, handlers={}).queue
    async with AsyncSession(c.engine, expire_on_commit=False) as s:
        job = await queue.enqueue(
            s,
            workspace_id=c.workspace_id,
            type="weekly_learnings",
            payload={"brand_id": str(brand)},
        )
        await s.commit()
    registry, fake = registry_for(c.engine, *script)
    handlers = {"weekly_learnings": partial(handler.run, registry=registry)}
    assert await make_worker(c.engine, handlers=handlers).run_once()
    return await job_row(c.engine, job.id), fake


async def add(c: Committed, brand: uuid.UUID, text: str, **values: Any) -> uuid.UUID:
    row = Learning(
        workspace_id=c.workspace_id,
        brand_id=brand,
        text=text,
        **{"evidence": "e", "posts": []} | values,
    )
    async with AsyncSession(c.engine, expire_on_commit=False) as s:
        s.add(row)
        await s.commit()
    return row.id


async def texts(c: Committed, brand: uuid.UUID) -> list[str]:
    async with AsyncSession(c.engine) as s:
        return await learnings.for_prompt(s, c.workspace_id, brand)


def sent_data(fake: Any) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(fake.calls[0]["prompt"].removeprefix(weekly_learnings.HEADER))
    return data


async def review(c: Committed, post: uuid.UUID, version: int, kind: str, **values: Any) -> None:
    await sql(
        c.engine,
        "INSERT INTO review_events (id, workspace_id, post_id, kind, version, reasons, note,"
        " created_at) VALUES (gen_random_uuid(), :w, :p, :k, :v, CAST(:r AS jsonb), :n, :at)",
        w=c.workspace_id,
        p=post,
        k=kind,
        v=version,
        r=json.dumps(values["reasons"]) if "reasons" in values else None,
        n=values.get("note"),
        at=values.get("at", NOW - timedelta(days=1)),
    )


@pytest.fixture
def pinned_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(calendar, "now", lambda: NOW)


@pytest.mark.usefixtures("pinned_clock")
class TestSchedule:
    def test_fr_i5_the_update_is_every_monday_at_six_in_the_brands_zone(self) -> None:
        due = weekly_learnings.next_due
        assert due(NOW, TZ) == MONDAY
        assert due(MONDAY - timedelta(seconds=1), TZ) == MONDAY
        assert due(MONDAY, TZ) == MONDAY + timedelta(days=7)
        # Summer time starts on Sunday 29 March in Berlin.
        assert due(datetime(2026, 3, 27, tzinfo=UTC), "Europe/Berlin") == datetime(
            2026, 3, 30, 4, tzinfo=UTC
        )

    async def test_fr_i5_a_due_brand_gets_one_job_a_week(
        self, committed: Committed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        brand = await add_brand(e, ws)
        assert await weekly_learnings.schedule(e) == 0  # a new brand waits for Monday
        (row,) = await rows(e, "SELECT learnings_due_at FROM brands WHERE id = :b", b=brand)
        assert row["learnings_due_at"] == MONDAY
        monkeypatch.setattr(calendar, "now", lambda: MONDAY + timedelta(minutes=1))
        assert await weekly_learnings.schedule(e) == 1
        assert await weekly_learnings.schedule(e) == 0
        (job,) = await rows(e, "SELECT * FROM jobs WHERE type = 'weekly_learnings'")
        assert job["payload"] == {"brand_id": str(brand)}
        (row,) = await rows(e, "SELECT learnings_due_at FROM brands WHERE id = :b", b=brand)
        assert row["learnings_due_at"] == MONDAY + timedelta(days=7)

    async def test_fr_i5_a_workspace_being_deleted_is_left_alone(
        self, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        await add_brand(e, ws)
        await sql(e, "UPDATE brands SET learnings_due_at = :t", t=NOW - timedelta(hours=1))
        await sql(e, "UPDATE workspaces SET delete_after = now() WHERE id = :w", w=ws)
        assert await weekly_learnings.schedule(e) == 0


@pytest.mark.usefixtures("pinned_clock")
class TestJob:
    async def test_fr_i5_it_reads_the_results_and_the_rejects_and_stores_what_they_teach(
        self, committed: Committed
    ) -> None:
        c = committed
        brand = await add_brand(c.engine, c.workspace_id)
        best = await measured(c, brand, likes=30, saves=12)
        await measured(c, brand, likes=1)
        await measured(c, brand, reach=None, likes=None)  # not measured: not shown
        await measured(c, brand, at=NOW - timedelta(days=70), likes=90)  # too long ago
        waiting = await add_post(c.engine, c.workspace_id, brand, status="needs_review")
        await review(c, waiting.post_id, 1, "reject", reasons=["bad_image"], note="Looks stock")
        await review(c, waiting.post_id, 3, "reject", reasons=["tone"])
        await review(c, waiting.post_id, 4, "undo")  # taken back
        job, fake = await run(
            c,
            brand,
            answer(
                ("Open with\nthe dish.", [1, 1, 99, 2], "saves"), ("No stock photos.", [], None)
            ),
        )
        assert job["result"] == {"outcome": "learned", "added": 2, "ended": 0}
        data = sent_data(fake)
        assert [(p["n"], p["engagements"], p["saves"]) for p in data["posts"]] == [
            (1, 42, 12),
            (2, 1, None),
        ]
        assert data["pillars"][0]["posts"] == 2
        assert [(r["reasons"], r["note"]) for r in data["turned_down"]] == [
            (["bad_image"], "Looks stock")
        ]
        async with AsyncSession(c.engine) as s:
            first, second = await learnings.current(s, c.workspace_id, brand)
        assert (first.text, second.text) == ("Open with the dish.", "No stock photos.")
        # Our number for each post, and none where the platform gave none.
        assert [(p["metric"], p["value"]) for p in first.posts] == [("saves", 12), (None, None)]
        assert first.posts[0]["variant_id"] == str(best.variants["instagram"])

    async def test_fr_i5_nothing_to_learn_from_calls_no_model_and_changes_nothing(
        self, committed: Committed
    ) -> None:
        brand = await add_brand(committed.engine, committed.workspace_id)
        await add(committed, brand, "Old")
        job, fake = await run(committed, brand)
        assert (job["result"], fake.calls) == ({"outcome": "nothing_yet"}, [])
        assert await texts(committed, brand) == ["Old"]

    async def test_fr_i5_pinned_and_repeated_learnings_stay_and_the_rest_become_history(
        self, committed: Committed
    ) -> None:
        c = committed
        brand = await add_brand(c.engine, c.workspace_id)
        await measured(c, brand)
        repeated = await add(c, brand, "Post at 6pm.")
        await add(c, brand, "Pinned.", pinned=True)
        gone = await add(c, brand, "Use #food.")
        job, fake = await run(
            c, brand, answer(("post at 6pm.", [], None), ("pinned.", [], None), ("New.", [], None))
        )
        assert job["result"] == {"outcome": "learned", "added": 1, "ended": 1}
        assert sent_data(fake)["current_learnings"][0] == {"text": "Pinned.", "pinned": True}
        assert await texts(c, brand) == ["Pinned.", "Post at 6pm.", "New."]
        found = await rows(c.engine, "SELECT id, evidence, ended_reason FROM learnings")
        by_id = {r["id"]: r for r in found}
        assert by_id[repeated]["evidence"] == "Why: post at 6pm."  # refreshed in place
        assert by_id[gone]["ended_reason"] == "replaced"
        # An empty answer forgets nothing.
        job, _ = await run(c, brand, answer())
        assert job["result"] == {"outcome": "learned", "added": 0, "ended": 0}
        assert len(await texts(c, brand)) == 3
        # Nor does one that only repeats a pinned one.
        job, _ = await run(c, brand, answer(("Pinned.", [], None)))
        assert job["result"] == {"outcome": "learned", "added": 0, "ended": 0}

    async def test_fr_i5_a_removed_learning_never_comes_back(self, committed: Committed) -> None:
        c = committed
        brand = await add_brand(c.engine, c.workspace_id)
        await measured(c, brand)
        await add(c, brand, "Never post memes.", ended_at=NOW, ended_reason="removed")
        await add(c, brand, "Post at 6pm.", ended_at=NOW, ended_reason="replaced")
        job, fake = await run(
            c, brand, answer(("never post memes.", [], None), ("Post at 6pm.", [], None))
        )
        assert job["result"] == {"outcome": "learned", "added": 1, "ended": 0}
        assert sent_data(fake)["removed_learnings"] == ["Never post memes."]
        assert await texts(c, brand) == ["Post at 6pm."]

    async def test_fr_i5_two_that_differ_only_in_case_both_count(
        self, committed: Committed
    ) -> None:
        c = committed
        brand = await add_brand(c.engine, c.workspace_id)
        await measured(c, brand)
        for first in "Aa":
            await add(c, brand, first + "x" * 299)
        new: list[tuple[str, list[int], str | None]] = [
            (letter * 300, [], None) for letter in "bcdef"
        ]
        job, _ = await run(c, brand, answer(*new))
        assert job["result"] == {"outcome": "learned", "added": 5, "ended": 2}
        assert sum(map(len, await texts(c, brand))) == LIMIT

    async def test_fr_i5_text_repeated_word_for_word_is_the_same_learning(
        self, committed: Committed
    ) -> None:
        c = committed
        brand = await add_brand(c.engine, c.workspace_id)
        await measured(c, brand)
        # Joined emoji, a zero-width non-joiner and two spaces.
        old = [
            "Use the \U0001f9d1\u200d\U0001f373 emoji",
            "\u0645\u06cc\u200c\u062e",
            "Two  spaces",
        ]
        for text in old:
            await add(c, brand, text)
        # More than six: the rest is dropped, not the answer.
        items: list[tuple[str, list[int], str | None]] = [(t, [], None) for t in [*old, *"123456"]]
        job, _ = await run(c, brand, answer(*items))
        assert job["result"] == {"outcome": "learned", "added": 3, "ended": 0}
        assert await texts(c, brand) == [*old, *"123"]

    async def test_fr_i5_an_edit_made_while_it_ran_is_kept(
        self, committed: Committed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        c = committed
        brand = await add_brand(c.engine, c.workspace_id)
        await measured(c, brand)
        edited = await add(c, brand, "Post at 6pm.")
        store = weekly_learnings._store

        async def after_an_edit(*args: Any) -> Any:
            await sql(c.engine, "UPDATE learnings SET text = 'Mine.' WHERE id = :i", i=edited)
            return await store(*args)

        monkeypatch.setattr(weekly_learnings, "_store", after_an_edit)
        await run(c, brand, answer(("New.", [], None)))
        assert await texts(c, brand) == ["Mine.", "New."]

    async def test_fr_i5_the_block_never_passes_1500_characters(self, committed: Committed) -> None:
        c = committed
        brand = await add_brand(c.engine, c.workspace_id)
        await measured(c, brand)
        await add(c, brand, "p" * 700, pinned=True)
        long: list[tuple[str, list[int], str | None]] = [
            (f"{letter} " + "word " * 100, [], None) for letter in "abcd"
        ]
        await run(c, brand, answer(*long, ("Short.", [], None)))
        kept = await texts(c, brand)
        assert sum(map(len, kept)) <= LIMIT
        assert [t[0] for t in kept] == ["p", "a", "b", "S"]
        assert kept[1].endswith("word…")


class TestPrompts:
    def test_fr_i5_a_post_prompt_has_the_learnings_only_when_there_are_some(self) -> None:
        def data(**kw: Any) -> dict[str, Any]:
            prompt = post_generation.build_post_prompt(*prompt_inputs(), **kw)
            found: dict[str, Any] = json.loads(
                prompt.removeprefix(post_generation.POST_PROMPT_HEADER)
            )
            return found

        assert "learnings" not in data()
        assert data(learned=["Open with the dish."])["learnings"] == ["Open with the dish."]
        assert "learnings" in post_generation.POST_SYSTEM
        assert "learnings" in calendar.CALENDAR_SYSTEM

    async def test_fr_i5_the_calendar_is_planned_with_them(self, env: Env) -> None:
        await env.ready()
        await add(env.c, env.brand_id, "Post at 6pm.")
        await add(env.c, env.brand_id, "Gone.", ended_at=NOW, ended_reason="removed")
        assert (await env.generate()).status_code == 202
        registry, fake = registry_for(env.c.engine)
        await env.run(registry)
        prompt = fake.calls[0]["prompt"].removeprefix(calendar.CALENDAR_PROMPT_HEADER)
        assert json.loads(prompt)["learnings"] == ["Post at 6pm."]


class TestRoutes:
    async def test_fr_i5_the_page_shows_them_with_their_posts_and_the_history(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        c = committed
        brand = await add_brand(c.engine, c.workspace_id)
        url = f"/v1/brands/{brand}/learnings"
        headers = as_(await c.sign_in("viewer"))
        body = (await web.get(url, headers=headers)).json()
        assert (body["items"], body["history"], body["updated_at"]) == ([], [], None)
        assert datetime.fromisoformat(body["next_update_at"]) == MONDAY
        post = await measured(c, brand, saves=7)
        await show(c, post, photo := await add_photo(c, brand))
        await add(c, brand, "Gone.", ended_at=NOW, ended_reason="replaced")
        await run(c, brand, answer(("Close-ups work.", [1], "saves")))
        body = (await web.get(url, headers=headers)).json()
        assert datetime.fromisoformat(body["updated_at"]) == NOW
        (item,) = body["items"]
        (behind,) = item["posts"]
        assert f"{photo}.png" in behind.pop("image_url")
        assert behind == {
            "post_id": str(post.post_id),
            "platform": "instagram",
            "metric": "saves",
            "value": 7,
            "alt_text": "A bowl of tonkotsu ramen",
        }
        assert (item["text"], item["pinned"]) == ("Close-ups work.", False)
        assert [(h["text"], h["reason"], h["removed_by"]) for h in body["history"]] == [
            ("Gone.", "replaced", None)
        ]

    async def test_fr_i5_an_editor_edits_pins_and_removes_a_viewer_only_reads(
        self, web: httpx.AsyncClient, committed: Committed, other_workspace: uuid.UUID
    ) -> None:
        c = committed
        brand = await add_brand(c.engine, c.workspace_id)
        row = f"/v1/learnings/{await add(c, brand, 'Old.')}"
        viewer = as_(await c.sign_in("viewer"))
        r = await web.patch(row, json={"pinned": True}, headers=viewer)
        assert r.status_code == 403
        editor = as_(await c.sign_in("editor"))
        r = await web.patch(row, json={"text": " New. ", "pinned": True}, headers=editor)
        assert (r.status_code, r.json()["text"], r.json()["pinned"]) == (200, "New.", True)
        for text in ("", " ", "a\nb", "x" * 301):
            r = await web.patch(row, json={"text": text}, headers=editor)
            assert r.status_code == 422, text
        await add(c, brand, "y" * 1490)
        assert (await web.patch(row, json={"text": "123456"}, headers=editor)).status_code == 200
        r = await web.patch(row, json={"text": "12345678901"}, headers=editor)
        assert (r.status_code, error_code(r)) == (422, "learnings_too_long")
        assert (await web.delete(row, headers=editor)).status_code == 204
        for r in (
            await web.delete(row, headers=editor),
            await web.patch(row, json={"pinned": False}, headers=editor),
        ):
            assert (r.status_code, error_code(r)) == (404, "learning_not_found")
        body = (await web.get(f"/v1/brands/{brand}/learnings", headers=editor)).json()
        (gone,) = body["history"]
        assert (gone["text"], gone["reason"]) == ("123456", "removed")
        assert "@" in gone["removed_by"]
