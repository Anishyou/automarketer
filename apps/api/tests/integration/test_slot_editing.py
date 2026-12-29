"""Calendar slot editing (FR-D4): move, new idea, add and remove a slot."""

import asyncio
import importlib
import json
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from functools import partial
from typing import Any

import holidays
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import Committed
from tests.helpers import add_job, as_, client_for, job_row, make_app, make_worker, sql, wait_until
from tests.integration.test_brand_profile import profile, seed
from tests.integration.test_calendar import registry_for, rows, scalar, strategy_body
from tests.integration.test_crawl_job import HOME, make_brand, other_workspace

NOW = datetime(2027, 1, 4, 12, 0, tzinfo=UTC)  # a Monday
PILLARS = [{"name": n, "angles": ["a"]} for n in ("Food tips", "Offers", "Events", "Team")]
CADENCE = {
    p: {"per_week": 1, "auto": True, "days": [], "time": "18:00"}
    for p in ("instagram", "facebook", "gbp")
}
OLD = {"idea": "Old idea", "why_now": "Old why", "cites_kind": "season", "cites_label": "winter"}


def cal() -> Any:
    return importlib.import_module("app.services.strategy.calendar")


def bp() -> Any:
    return importlib.import_module("app.services.brand_profile")


def pg() -> Any:
    return importlib.import_module("app.services.post_generation")


def handler() -> Any:
    return importlib.import_module("app.workers.handlers.slot_idea")


def iso(at: datetime) -> str:
    return at.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def day(n: int, hour: int = 18, minute: int = 0) -> datetime:
    """`n` days after the pinned clock's date, at hour:minute UTC."""
    return datetime.combine(NOW.date() + timedelta(days=n), datetime.min.time(), UTC) + timedelta(
        hours=hour, minutes=minute
    )


def err(r: httpx.Response) -> str:
    code: str = r.json()["error"]["code"]
    return code


class Env:
    def __init__(
        self, c: Committed, client: httpx.AsyncClient, token: str, brand_id: uuid.UUID
    ) -> None:
        self.c, self.client, self.token, self.brand_id = c, client, token, brand_id

    @property
    def url(self) -> str:
        return f"/v1/brands/{self.brand_id}"

    async def save_strategy(self, **changes: Any) -> None:
        body = strategy_body(pillars=PILLARS, cadence=CADENCE, **changes)
        r = await self.client.put(self.url + "/strategy", json=body, headers=as_(self.token))
        assert r.status_code == 200, r.text

    async def ready(self, tz: str = "UTC", **settings: Any) -> None:
        """Profile, saved strategy (Food tips; instagram, facebook, gbp) and brand settings."""
        await seed(self.c, self.brand_id, profile())
        await self.save_strategy()
        r = await self.client.patch(
            self.url, json={"timezone": tz, **settings}, headers=as_(self.token)
        )
        assert r.status_code == 200, r.text

    async def add_slot(
        self, at: datetime, platform: str = "instagram", **changes: Any
    ) -> uuid.UUID:
        fields: dict[str, Any] = {
            "pillar": "Food tips",
            "format": "image",
            **OLD,
            **changes,
        }
        slot = importlib.import_module("app.domain.calendar").CalendarSlot(
            workspace_id=self.c.workspace_id,
            brand_id=self.brand_id,
            platform=platform,
            starts_at=at,
            **fields,
        )
        async with AsyncSession(self.c.engine, expire_on_commit=False) as s:
            s.add(slot)
            await s.commit()
        sid: uuid.UUID = slot.id
        return sid

    async def add_post(self, slot_id: uuid.UUID) -> None:
        post = importlib.import_module("app.domain.posts").Post(
            workspace_id=self.c.workspace_id,
            brand_id=self.brand_id,
            slot_id=slot_id,
            status="needs_review",
        )
        async with AsyncSession(self.c.engine) as s:
            s.add(post)
            await s.commit()

    async def patch(
        self, slot_id: Any, body: dict[str, Any] | str, token: str | None = None
    ) -> httpx.Response:
        kw: dict[str, Any] = (
            {"content": body, "headers": {"content-type": "application/json"}}
            if isinstance(body, str)
            else {"json": body}
        )
        headers = {**as_(token or self.token), **kw.pop("headers", {})}
        return await self.client.patch(f"/v1/calendar-slots/{slot_id}", headers=headers, **kw)

    async def delete(self, slot_id: Any, token: str | None = None) -> httpx.Response:
        return await self.client.delete(
            f"/v1/calendar-slots/{slot_id}", headers=as_(token or self.token)
        )

    async def add(self, body: dict[str, Any], token: str | None = None) -> httpx.Response:
        return await self.client.post(
            self.url + "/calendar/slots", json=body, headers=as_(token or self.token)
        )

    async def calendar(self, frm: str = "2027-01-05", to: str = "2027-04-05") -> httpx.Response:
        return await self.client.get(
            self.url + f"/calendar?from={frm}&to={to}", headers=as_(self.token)
        )

    async def slot(self, slot_id: uuid.UUID) -> dict[str, Any]:
        found = await rows(self.c.engine, "SELECT * FROM calendar_slots WHERE id = :i", i=slot_id)
        assert len(found) == 1, found
        return found[0]

    async def state(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Every slot row and every slot_idea job: what a refused request must leave alone."""
        return (
            await rows(self.c.engine, "SELECT * FROM calendar_slots ORDER BY id"),
            await rows(
                self.c.engine,
                "SELECT id, status, cancel_requested, payload FROM jobs"
                " WHERE type = 'slot_idea' ORDER BY id",
            ),
        )

    async def refused(self, r: httpx.Response, status: int, code: str, before: Any) -> None:
        assert r.status_code == status, r.text
        assert err(r) == code, r.text
        assert await self.state() == before

    async def idea_jobs(self) -> list[dict[str, Any]]:
        return await rows(self.c.engine, "SELECT * FROM jobs WHERE type = 'slot_idea'")

    async def run_idea(self, registry: Any) -> None:
        # Only the job under test may be claimable.
        await sql(
            self.c.engine,
            "UPDATE jobs SET status = 'succeeded' WHERE type <> 'slot_idea' AND status = 'queued'",
        )
        worker = make_worker(
            self.c.engine, handlers={"slot_idea": partial(handler().run, registry=registry)}
        )
        assert await worker.run_once() is True

    async def request_idea(self, slot_id: uuid.UUID) -> str:
        r = await self.patch(slot_id, {"regenerate_idea": True})
        assert r.status_code == 200, r.text
        job_id: str = r.json()["job_id"]
        assert job_id
        return job_id


@pytest.fixture
async def env(committed: Committed, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Env]:
    monkeypatch.setattr(cal(), "now", lambda: NOW)
    app = make_app()

    async def override() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(committed.engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[importlib.import_module("app.db.session").get_db] = override
    async with client_for(app) as client:
        client.base_url = httpx.URL("https://test")
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        yield Env(committed, client, await committed.sign_in("editor"), brand_id)


KINDS = ["move", "regenerate", "delete"]


async def send(env: Env, kind: str, slot_id: uuid.UUID) -> httpx.Response:
    if kind == "delete":
        return await env.delete(slot_id)
    body = {"starts_at": iso(day(20))} if kind == "move" else {"regenerate_idea": True}
    return await env.patch(slot_id, body)


def during(fake: Any, action: Callable[[], Awaitable[None]]) -> None:
    """Run `action` from inside the provider call (lesson 20)."""
    complete_json = fake.complete_json

    async def wrapped(**kw: Any) -> Any:
        await action()
        return await complete_json(**kw)

    fake.complete_json = wrapped


def prompt_data(call: dict[str, Any]) -> dict[str, Any]:
    prompt: str = call["prompt"]
    data, _ = json.JSONDecoder().raw_decode(prompt[prompt.index("{") :])
    out: dict[str, Any] = data
    return out


def one_idea(**changes: Any) -> str:
    return json.dumps(
        {
            "ideas": [
                {
                    "idea": "New idea",
                    "why_now": "New why",
                    "offer": None,
                    "weather": False,
                    **changes,
                }
            ]
        }
    )


class TestFR_D4:
    # --- AC1: move -------------------------------------------------------------------------

    async def test_fr_d4_1_move_sets_the_utc_time_and_queues_nothing(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        before = await env.slot(sid)
        r = await env.patch(sid, {"starts_at": "2027-01-12T10:15:00+01:00"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert set(body) == {"slot", "job_id"}
        assert body["job_id"] is None
        assert body["slot"]["id"] == str(sid)
        assert body["slot"]["post_id"] is None
        assert parse(body["slot"]["starts_at"]) == datetime(2027, 1, 12, 9, 15, tzinfo=UTC)
        after = await env.slot(sid)
        assert after["starts_at"] == datetime(2027, 1, 12, 9, 15, tzinfo=UTC)
        for k in ("pillar", "format", "idea", "why_now", "cites_kind", "cites_label"):
            assert after[k] == before[k]
        assert await env.idea_jobs() == []

    async def test_fr_d4_1_same_instant_in_another_offset_changes_nothing(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        before = await env.state()
        r = await env.patch(sid, {"starts_at": "2027-01-09T20:00:00+02:00"})  # = 18:00Z
        assert r.status_code == 200, r.text
        assert r.json()["job_id"] is None
        assert parse(r.json()["slot"]["starts_at"]) == day(5)
        assert await env.state() == before

    async def test_fr_d4_1_equal_instant_is_not_bounds_or_gap_checked(self, env: Env) -> None:
        await env.ready()
        # A slot 90 minutes from another one of its platform, already stored: an equal instant
        # is no change, so the gap rule does not run.
        sid = await env.add_slot(day(5))
        await env.add_slot(day(5, 19, 30))
        before = await env.state()
        r = await env.patch(sid, {"starts_at": iso(day(5))})
        assert r.status_code == 200, r.text
        assert await env.state() == before

    async def test_fr_d4_1_empty_body_is_a_no_op(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        before = await env.state()
        r = await env.patch(sid, {})
        assert r.status_code == 200, r.text
        assert r.json()["job_id"] is None
        assert await env.state() == before

    async def test_fr_d4_1b_holiday_slot_moved_to_another_day_is_recited_to_the_season(
        self, env: Env
    ) -> None:
        await env.ready("UTC", country="DE")
        sid = await env.add_slot(
            day(6), why_now="Epiphany", cites_kind="holiday", cites_label="Epiphany"
        )
        r = await env.patch(sid, {"starts_at": iso(day(7))})
        assert r.status_code == 200, r.text
        assert r.json()["slot"]["cites"] == {"kind": "season", "label": "winter"}
        assert r.json()["slot"]["why_now"] == ""
        row = await env.slot(sid)
        assert (row["cites_kind"], row["cites_label"], row["why_now"]) == ("season", "winter", "")
        assert row["idea"] == "Old idea"

    async def test_fr_d4_1b_holiday_slot_moved_within_its_local_day_keeps_the_cite(
        self, env: Env
    ) -> None:
        await env.ready("UTC", country="DE")
        sid = await env.add_slot(
            day(6), why_now="Epiphany", cites_kind="holiday", cites_label="Epiphany"
        )
        before = await env.slot(sid)
        r = await env.patch(sid, {"starts_at": iso(day(6, 9))})
        assert r.status_code == 200, r.text
        after = await env.slot(sid)
        assert after["starts_at"] == day(6, 9)
        for k in ("why_now", "cites_kind", "cites_label"):
            assert after[k] == before[k]

    async def test_fr_d4_1b_the_local_day_is_the_brand_zone_day(self, env: Env) -> None:
        await env.ready("Europe/Berlin", country="DE")
        # 2027-01-10 23:30Z is local 00:30 on the 11th; 22:30Z is local 23:30 on the 10th.
        sid = await env.add_slot(
            day(6, 23, 30), why_now="Epiphany", cites_kind="holiday", cites_label="Epiphany"
        )
        r = await env.patch(sid, {"starts_at": iso(day(6, 22, 30))})
        assert r.status_code == 200, r.text
        row = await env.slot(sid)
        assert (row["cites_kind"], row["why_now"]) == ("season", "")

    async def test_fr_d4_1b_season_slot_keeps_its_cite_within_the_season(self, env: Env) -> None:
        await env.ready("UTC", country="DE")
        sid = await env.add_slot(day(6))
        r = await env.patch(sid, {"starts_at": iso(day(8))})
        assert r.status_code == 200, r.text
        row = await env.slot(sid)
        assert (row["cites_kind"], row["cites_label"], row["why_now"]) == (
            "season",
            "winter",
            "Old why",
        )

    async def test_fr_d4_1b_season_slot_moved_into_another_season_is_recited(
        self, env: Env
    ) -> None:
        await env.ready("UTC", country="DE")
        sid = await env.add_slot(day(6))
        r = await env.patch(sid, {"starts_at": "2027-03-02T18:00:00Z"})
        assert r.status_code == 200, r.text
        assert r.json()["slot"]["cites"] == {"kind": "season", "label": "spring"}
        assert r.json()["slot"]["why_now"] == ""
        row = await env.slot(sid)
        assert (row["cites_kind"], row["cites_label"], row["why_now"]) == ("season", "spring", "")

    async def test_fr_d4_1b_offer_slot_keeps_its_cite_and_why_now(self, env: Env) -> None:
        await env.ready("UTC", country="DE")
        sid = await env.add_slot(day(6), cites_kind="offer", cites_label="Happy hour hand rolls")
        r = await env.patch(sid, {"starts_at": "2027-03-02T18:00:00Z"})
        assert r.status_code == 200, r.text
        row = await env.slot(sid)
        assert (row["cites_kind"], row["cites_label"], row["why_now"]) == (
            "offer",
            "Happy hour hand rolls",
            "Old why",
        )

    # --- AC2: bounds -----------------------------------------------------------------------

    @pytest.mark.parametrize(
        "at",
        [
            iso(NOW),
            iso(NOW - timedelta(days=1)),
            iso(NOW + timedelta(days=367)),
            "0001-01-01T00:00:00Z",
            "9999-12-31T23:59:59Z",
        ],
        ids=["now", "past", "367_days", "year_1", "year_9999"],
    )
    async def test_fr_d4_2_out_of_bounds_time_is_invalid_slot_time(self, at: str, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        before = await env.state()
        r = await env.patch(sid, {"starts_at": at})
        await env.refused(r, 422, "invalid_slot_time", before)

    async def test_fr_d4_2_366_days_ahead_is_accepted(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        r = await env.patch(sid, {"starts_at": iso(NOW + timedelta(days=366))})
        assert r.status_code == 200, r.text
        assert (await env.slot(sid))["starts_at"] == NOW + timedelta(days=366)

    @pytest.mark.parametrize(
        "body",
        [
            {"starts_at": "2027-01-12T10:00:00"},
            {"starts_at": "next tuesday"},
            {"regenerate_idea": "maybe"},
            {"regenerate_idea": 5},
            {"surprise": 1},
        ],
        ids=["naive", "malformed", "not_bool", "int", "extra"],
    )
    async def test_fr_d4_2_bad_body_is_a_validation_error_before_anything_else(
        self, body: dict[str, Any], env: Env
    ) -> None:
        await env.ready()
        past = await env.add_slot(NOW - timedelta(hours=1))  # would be 409 slot_started
        before = await env.state()
        r = await env.patch(past, body)
        await env.refused(r, 422, "validation_error", before)

    # --- AC3: gap --------------------------------------------------------------------------

    async def test_fr_d4_3_within_two_hours_of_a_same_platform_slot_is_too_close(
        self, env: Env
    ) -> None:
        await env.ready()
        a = await env.add_slot(day(3))
        await env.add_slot(day(10))  # instagram at t0
        before = await env.state()
        for at in (day(10, 19, 59), day(10, 16, 1), day(10)):
            r = await env.patch(a, {"starts_at": iso(at)})
            await env.refused(r, 409, "slot_too_close", before)
        r = await env.patch(a, {"starts_at": iso(day(10, 20))})  # exactly 2 h
        assert r.status_code == 200, r.text
        assert (await env.slot(a))["starts_at"] == day(10, 20)

    async def test_fr_d4_3_exactly_two_hours_before_is_accepted(self, env: Env) -> None:
        await env.ready()
        a = await env.add_slot(day(3))
        await env.add_slot(day(10))
        r = await env.patch(a, {"starts_at": iso(day(10, 16))})
        assert r.status_code == 200, r.text

    async def test_fr_d4_3_another_platform_at_the_same_time_is_accepted(self, env: Env) -> None:
        await env.ready()
        a = await env.add_slot(day(3))
        await env.add_slot(day(10), platform="facebook")
        r = await env.patch(a, {"starts_at": iso(day(10))})
        assert r.status_code == 200, r.text
        assert (await env.slot(a))["starts_at"] == day(10)

    async def test_fr_d4_3_the_slot_itself_does_not_count_for_the_gap(self, env: Env) -> None:
        await env.ready()
        a = await env.add_slot(day(5))
        r = await env.patch(a, {"starts_at": iso(day(5, 18, 30))})
        assert r.status_code == 200, r.text
        assert (await env.slot(a))["starts_at"] == day(5, 18, 30)

    # --- AC4: a post, or a post on its way -------------------------------------------------

    @pytest.mark.parametrize("kind", KINDS)
    async def test_fr_d4_4_a_slot_with_a_post_is_refused(self, kind: str, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        await env.add_post(sid)
        before = await env.state()
        await env.refused(await send(env, kind, sid), 409, "slot_has_post", before)
        q = "SELECT count(*) FROM posts WHERE slot_id = :s"
        assert await scalar(env.c.engine, q, s=sid) == 1  # DELETE never cascades into the post

    @pytest.mark.parametrize("kind", KINDS)
    async def test_fr_d4_4_a_queued_post_generation_job_blocks(self, kind: str, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        await add_job(
            env.c.engine,
            env.c.workspace_id,
            "post_generation",
            {"slot_id": str(sid)},
            max_attempts=1,
        )
        before = await env.state()
        await env.refused(await send(env, kind, sid), 409, "slot_has_post", before)

    @pytest.mark.parametrize("kind", KINDS)
    async def test_fr_d4_4_a_running_post_generation_job_blocks(self, kind: str, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        job = await add_job(
            env.c.engine,
            env.c.workspace_id,
            "post_generation",
            {"slot_id": str(sid)},
            max_attempts=1,
        )
        await sql(env.c.engine, "UPDATE jobs SET status = 'running' WHERE id = :i", i=job)
        before = await env.state()
        await env.refused(await send(env, kind, sid), 409, "slot_has_post", before)

    @pytest.mark.parametrize("kind", KINDS)
    async def test_fr_d4_4_a_job_queued_while_the_request_waits_on_the_lock_blocks(
        self, kind: str, env: Env
    ) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        before = await env.state()
        slot_cls = importlib.import_module("app.domain.calendar").CalendarSlot
        async with AsyncSession(env.c.engine) as holder:
            await holder.execute(select(slot_cls.id).where(slot_cls.id == sid).with_for_update())
            task = asyncio.create_task(send(env, kind, sid))

            async def waiting() -> bool:
                q = "SELECT count(*) FROM pg_locks WHERE NOT granted"
                return bool(await scalar(env.c.engine, q))

            await wait_until(waiting)
            assert not task.done()
            # post_generation.request holds the slot lock too, then commits and releases it.
            await pg().request(holder, env.c.workspace_id, sid)
        r = await task
        assert r.status_code == 409, r.text
        assert err(r) == "slot_has_post"
        slots_before, _ = before
        assert (await env.state())[0] == slots_before
        assert await env.idea_jobs() == []

    async def test_fr_d4_4_a_cancel_requested_post_generation_job_does_not_block(
        self, env: Env
    ) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        job = await add_job(
            env.c.engine,
            env.c.workspace_id,
            "post_generation",
            {"slot_id": str(sid)},
            max_attempts=1,
        )
        await sql(
            env.c.engine,
            "UPDATE jobs SET status = 'running', cancel_requested = true WHERE id = :i",
            i=job,
        )
        for kind in ("move", "regenerate"):
            r = await send(env, kind, sid)
            assert r.status_code == 200, r.text
        r = await env.delete(sid)
        assert r.status_code == 204, r.text

    async def test_fr_d4_4b_a_past_slot_with_a_post_is_slot_started(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(NOW - timedelta(hours=1))
        await env.add_post(sid)
        before = await env.state()
        r = await env.patch(sid, {"starts_at": iso(day(5))})
        await env.refused(r, 409, "slot_started", before)

    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"starts_at": iso(day(5))},
            {"starts_at": "9999-12-31T23:59:59Z"},
            {"starts_at": iso(NOW - timedelta(days=1))},
        ],
        ids=["empty", "equal_instant", "year_9999", "past_time"],
    )
    async def test_fr_d4_4b_a_future_slot_with_a_post_is_slot_has_post_before_the_rest(
        self, body: dict[str, Any], env: Env
    ) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        await env.add_post(sid)
        before = await env.state()
        await env.refused(await env.patch(sid, body), 409, "slot_has_post", before)

    async def test_fr_d4_4b_slot_has_post_comes_before_the_strategy_checks(self, env: Env) -> None:
        # No profile, no strategy.
        sid = await env.add_slot(day(5))
        await env.add_post(sid)
        before = await env.state()
        r = await env.patch(sid, {"regenerate_idea": True})
        await env.refused(r, 409, "slot_has_post", before)

    # --- AC5: started ----------------------------------------------------------------------

    @pytest.mark.parametrize("kind", KINDS + ["empty"])
    @pytest.mark.parametrize("age", [timedelta(hours=1), timedelta(0)], ids=["past", "now"])
    async def test_fr_d4_5_a_slot_that_started_is_refused(
        self, kind: str, age: timedelta, env: Env
    ) -> None:
        await env.ready()
        sid = await env.add_slot(NOW - age)
        before = await env.state()
        if kind == "empty":
            r = await env.patch(sid, {})
        else:
            r = await send(env, kind, sid)
        await env.refused(r, 409, "slot_started", before)

    async def test_fr_d4_5_slot_started_comes_before_the_time_checks(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(NOW - timedelta(hours=1))
        before = await env.state()
        r = await env.patch(sid, {"starts_at": "9999-12-31T23:59:59Z"})
        await env.refused(r, 409, "slot_started", before)

    # --- AC6: vanished, foreign, viewer ----------------------------------------------------

    @pytest.mark.parametrize("kind", ["move", "delete"])
    async def test_fr_d4_6_a_slot_deleted_before_the_lock_is_404(
        self, kind: str, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        original = bp()._lock_brand

        async def lock_then_delete(*a: Any, **kw: Any) -> Any:
            out = await original(*a, **kw)
            await sql(env.c.engine, "DELETE FROM calendar_slots WHERE id = :i", i=sid)
            return out

        monkeypatch.setattr(bp(), "_lock_brand", lock_then_delete)
        r = await send(env, kind, sid)
        assert r.status_code == 404, r.text
        assert err(r) == "calendar_slot_not_found"
        assert await env.idea_jobs() == []

    @pytest.mark.parametrize("kind", ["move", "delete"])
    async def test_fr_d4_6_foreign_unknown_and_malformed_ids_are_404(
        self, kind: str, env: Env
    ) -> None:
        await env.ready()
        async with other_workspace(env.c) as ws:
            foreign_brand = await make_brand(env.c.engine, ws, HOME)
            slot_cls = importlib.import_module("app.domain.calendar").CalendarSlot
            async with AsyncSession(env.c.engine, expire_on_commit=False) as s:
                foreign = slot_cls(
                    workspace_id=ws,
                    brand_id=foreign_brand,
                    platform="instagram",
                    starts_at=day(5),
                    pillar="Food tips",
                    format="image",
                    **OLD,
                )
                s.add(foreign)
                await s.commit()
            before = await env.state()
            for sid in (foreign.id, uuid.uuid4(), "not-a-uuid"):
                r = await send(env, kind, sid)  # type: ignore[arg-type]
                assert r.status_code == 404, r.text
                assert err(r) == "calendar_slot_not_found"
            assert await env.state() == before

    async def test_fr_d4_6_a_viewer_gets_403_on_every_write(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        viewer = await env.c.sign_in("viewer")
        before = await env.state()
        r = await env.patch(sid, {"starts_at": iso(day(6))}, token=viewer)
        assert r.status_code == 403, r.text
        r = await env.patch(sid, {"regenerate_idea": True}, token=viewer)
        assert r.status_code == 403, r.text
        r = await env.delete(sid, token=viewer)
        assert r.status_code == 403, r.text
        body = {
            "platform": "instagram",
            "starts_at": iso(day(9)),
            "pillar": "Food tips",
            "format": "image",
            "idea": "An idea",
        }
        r = await env.add(body, token=viewer)
        assert r.status_code == 403, r.text
        assert await env.state() == before

    # --- AC7: regenerate_idea --------------------------------------------------------------

    async def test_fr_d4_7_regenerate_idea_queues_one_slot_idea_job(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        before = (await env.slot(sid)).copy()
        r = await env.patch(sid, {"regenerate_idea": True})
        assert r.status_code == 200, r.text
        job_id = r.json()["job_id"]
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["type"] == "slot_idea"
        assert row["status"] == "queued"
        assert row["max_attempts"] == 1
        assert row["payload"] == {"slot_id": str(sid)}
        assert await env.slot(sid) == before

    async def test_fr_d4_7_a_second_request_returns_the_same_job(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        first = await env.request_idea(sid)
        assert await env.request_idea(sid) == first
        assert len(await env.idea_jobs()) == 1
        await sql(
            env.c.engine, "UPDATE jobs SET status = 'running' WHERE id = :i", i=uuid.UUID(first)
        )
        assert await env.request_idea(sid) == first

    async def test_fr_d4_7_a_cancel_requested_job_is_not_reused(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        first = await env.request_idea(sid)
        await sql(
            env.c.engine,
            "UPDATE jobs SET status = 'running', cancel_requested = true WHERE id = :i",
            i=uuid.UUID(first),
        )
        second = await env.request_idea(sid)
        assert second != first
        assert len(await env.idea_jobs()) == 2

    async def test_fr_d4_7_without_a_saved_strategy_it_is_409(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        sid = await env.add_slot(day(5))
        before = await env.state()
        r = await env.patch(sid, {"regenerate_idea": True})
        await env.refused(r, 409, "strategy_not_saved", before)

    async def test_fr_d4_7_without_a_profile_it_is_404(self, env: Env) -> None:
        await env.save_strategy()
        sid = await env.add_slot(day(5))
        before = await env.state()
        r = await env.patch(sid, {"regenerate_idea": True})
        await env.refused(r, 404, "profile_not_found", before)

    async def test_fr_d4_7_strategy_is_checked_before_the_profile(self, env: Env) -> None:
        sid = await env.add_slot(day(5))
        before = await env.state()
        r = await env.patch(sid, {"regenerate_idea": True})
        await env.refused(r, 409, "strategy_not_saved", before)

    async def test_fr_d4_7b_a_move_with_regenerate_and_no_strategy_changes_nothing(
        self, env: Env
    ) -> None:
        await seed(env.c, env.brand_id, profile())
        sid = await env.add_slot(day(5))
        before = await env.state()
        r = await env.patch(sid, {"starts_at": iso(day(6)), "regenerate_idea": True})
        await env.refused(r, 409, "strategy_not_saved", before)
        assert (await env.slot(sid))["starts_at"] == day(5)

    async def test_fr_d4_7b_a_too_close_move_with_regenerate_queues_nothing(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        await env.add_slot(day(10))
        before = await env.state()
        r = await env.patch(sid, {"starts_at": iso(day(10, 19)), "regenerate_idea": True})
        await env.refused(r, 409, "slot_too_close", before)

    async def test_fr_d4_7b_an_invalid_time_with_regenerate_queues_nothing(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        before = await env.state()
        body = {"starts_at": iso(NOW - timedelta(days=1)), "regenerate_idea": True}
        await env.refused(await env.patch(sid, body), 422, "invalid_slot_time", before)

    async def test_fr_d4_7b_move_with_regenerate_queues_the_job_and_the_prompt_has_the_new_day(
        self, env: Env
    ) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        new = day(8, 17, 45)
        r = await env.patch(sid, {"starts_at": iso(new), "regenerate_idea": True})
        assert r.status_code == 200, r.text
        job_id = r.json()["job_id"]
        assert job_id
        assert parse(r.json()["slot"]["starts_at"]) == new
        assert (await env.slot(sid))["starts_at"] == new
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert (row["type"], row["status"], row["max_attempts"]) == ("slot_idea", "queued", 1)
        registry, fake = registry_for(env.c.engine, one_idea())
        await env.run_idea(registry)
        assert (await job_row(env.c.engine, uuid.UUID(job_id)))["status"] == "succeeded"
        (call,) = fake.calls
        (entry,) = prompt_data(call)["slots"]
        assert entry["date"] == new.date().isoformat()
        assert entry["time"] == "17:45"

    async def test_fr_d4_7c_a_move_re_queues_a_queued_idea_job(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        first = await env.request_idea(sid)
        r = await env.patch(sid, {"starts_at": iso(day(6))})
        assert r.status_code == 200, r.text
        second = r.json()["job_id"]
        assert second and second != first
        assert (await job_row(env.c.engine, uuid.UUID(first)))["status"] == "cancelled"
        new = await job_row(env.c.engine, uuid.UUID(second))
        assert (new["status"], new["max_attempts"]) == ("queued", 1)
        assert new["payload"] == {"slot_id": str(sid)}

    async def test_fr_d4_7c_a_move_asks_a_running_idea_job_to_cancel(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        first = await env.request_idea(sid)
        await sql(
            env.c.engine, "UPDATE jobs SET status = 'running' WHERE id = :i", i=uuid.UUID(first)
        )
        r = await env.patch(sid, {"starts_at": iso(day(6))})
        assert r.status_code == 200, r.text
        second = r.json()["job_id"]
        assert second and second != first
        old = await job_row(env.c.engine, uuid.UUID(first))
        assert (old["status"], old["cancel_requested"]) == ("running", True)
        assert (await job_row(env.c.engine, uuid.UUID(second)))["status"] == "queued"

    # --- AC8: the slot_idea job ------------------------------------------------------------

    async def test_fr_d4_8_the_job_writes_the_idea_and_the_holiday(self, env: Env) -> None:
        await env.ready("Europe/Berlin", country="DE", region="BY")
        at = datetime(2027, 1, 5, 23, 30, tzinfo=UTC)  # 2027-01-06 00:30 in Berlin
        sid = await env.add_slot(at, why_now="Old why")
        job_id = await env.request_idea(sid)
        registry, fake = registry_for(
            env.c.engine, one_idea(idea="Dreikoenig special", why_now="Epiphany on Wednesday")
        )
        await env.run_idea(registry)
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["status"] == "succeeded", row["error"]
        assert row["result"]["outcome"] == "regenerated"
        assert row["result"]["slot_id"] == str(sid)
        slot = await env.slot(sid)
        assert slot["idea"] == "Dreikoenig special"
        assert slot["why_now"] == "Epiphany on Wednesday"
        assert slot["cites_kind"] == "holiday"
        names = holidays.country_holidays("DE", subdiv="BY", years=[2027])
        assert slot["cites_label"] == names[date(2027, 1, 6)]
        assert slot["starts_at"] == at
        (call,) = fake.calls
        data = prompt_data(call)
        assert data["previous_idea"] == "Old idea"
        (entry,) = data["slots"]
        assert entry["date"] == "2027-01-06"
        assert entry["time"] == "00:30"
        assert entry["holiday"] == names[date(2027, 1, 6)]
        assert call["output"] == "CalendarIdeas"
        assert call["system"] == cal().SLOT_IDEA_SYSTEM
        assert cal().SLOT_IDEA_SYSTEM.startswith(cal().CALENDAR_SYSTEM)
        assert len(cal().SLOT_IDEA_SYSTEM) > len(cal().CALENDAR_SYSTEM)

    async def test_fr_d4_8b_an_offer_index_cites_the_offer(self, env: Env) -> None:
        await env.ready("Europe/Berlin", country="DE", region="BY")
        sid = await env.add_slot(day(8))
        await env.request_idea(sid)
        registry, _ = registry_for(env.c.engine, one_idea(offer=0))
        await env.run_idea(registry)
        slot = await env.slot(sid)
        assert (slot["cites_kind"], slot["cites_label"]) == ("offer", "Happy hour hand rolls")
        assert (slot["idea"], slot["why_now"]) == ("New idea", "New why")

    async def test_fr_d4_8b_an_offer_out_of_range_ends_the_job_dead(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(8))
        job_id = await env.request_idea(sid)
        before = await env.slot(sid)
        registry, _ = registry_for(env.c.engine, one_idea(offer=5))
        await env.run_idea(registry)
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["status"] == "dead"
        assert row["error"]["code"] == "provider_invalid_output"
        assert await env.slot(sid) == before

    async def test_fr_d4_8b_a_brand_without_a_country_cites_the_season(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(8), cites_kind="offer", cites_label="Old offer")
        await env.request_idea(sid)
        registry, _ = registry_for(env.c.engine, one_idea())
        await env.run_idea(registry)
        slot = await env.slot(sid)
        assert (slot["cites_kind"], slot["cites_label"]) == ("season", "winter")
        assert slot["idea"] == "New idea"

    async def test_fr_d4_8b_the_job_runs_with_the_fake_providers(
        self, env: Env, fake_providers: Any
    ) -> None:
        await env.ready()
        sid = await env.add_slot(day(8))
        job_id = await env.request_idea(sid)
        await env.run_idea(fake_providers)
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["status"] == "succeeded", row["error"]
        slot = await env.slot(sid)
        assert slot["idea"] != "Old idea"
        assert 1 <= len(slot["idea"]) <= 120

    # --- AC9: skipped ----------------------------------------------------------------------

    async def _skipped(
        self, env: Env, sid: uuid.UUID, job_id: str, expect_calls: int, fake: Any
    ) -> list[dict[str, Any]]:
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["status"] == "succeeded", row["error"]
        assert row["result"] == {"outcome": "skipped"}
        assert len(fake.calls) == expect_calls
        return await rows(env.c.engine, "SELECT * FROM calendar_slots WHERE id = :i", i=sid)

    async def _during_case(
        self, env: Env, action: Callable[[uuid.UUID], Awaitable[None]], same_time: bool = True
    ) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        job_id = await env.request_idea(sid)
        before = await env.slot(sid)
        registry, fake = registry_for(env.c.engine, one_idea())

        async def act() -> None:
            await action(sid)

        during(fake, act)
        await env.run_idea(registry)
        (after,) = await self._skipped(env, sid, job_id, 1, fake)
        for k in ("idea", "why_now", "cites_kind", "cites_label"):
            assert after[k] == before[k]
        if same_time:
            assert after["starts_at"] == before["starts_at"]

    async def test_fr_d4_9_a_slot_moved_during_the_call_is_skipped(self, env: Env) -> None:
        async def move(sid: uuid.UUID) -> None:
            await sql(
                env.c.engine,
                "UPDATE calendar_slots SET starts_at = starts_at + interval '1 day' WHERE id = :i",
                i=sid,
            )

        await self._during_case(env, move, same_time=False)

    async def test_fr_d4_9_a_post_that_appeared_during_the_call_is_skipped(self, env: Env) -> None:
        await self._during_case(env, env.add_post)

    async def test_fr_d4_9_a_post_job_queued_during_the_call_is_skipped(self, env: Env) -> None:
        async def queue(sid: uuid.UUID) -> None:
            async with AsyncSession(env.c.engine) as s:
                await pg().request(s, env.c.workspace_id, sid)

        await self._during_case(env, queue)

    async def test_fr_d4_9_a_clock_past_the_start_during_the_call_is_skipped(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def pass_the_start(sid: uuid.UUID) -> None:
            monkeypatch.setattr(cal(), "now", lambda: day(5, 18, 1))

        await self._during_case(env, pass_the_start)

    async def test_fr_d4_9_a_strategy_saved_again_during_the_call_is_skipped(
        self, env: Env
    ) -> None:
        async def save(sid: uuid.UUID) -> None:
            await env.save_strategy(objective="sales")

        await self._during_case(env, save)

    async def test_fr_d4_9_a_slot_deleted_during_the_call_is_skipped(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        job_id = await env.request_idea(sid)
        registry, fake = registry_for(env.c.engine, one_idea())

        async def delete() -> None:
            await sql(env.c.engine, "DELETE FROM calendar_slots WHERE id = :i", i=sid)

        during(fake, delete)
        await env.run_idea(registry)
        assert await self._skipped(env, sid, job_id, 1, fake) == []

    async def test_fr_d4_9_a_slot_deleted_before_the_job_is_skipped_without_a_call(
        self, env: Env
    ) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        job_id = await env.request_idea(sid)
        await sql(env.c.engine, "DELETE FROM calendar_slots WHERE id = :i", i=sid)
        registry, fake = registry_for(env.c.engine, one_idea())
        await env.run_idea(registry)
        assert await self._skipped(env, sid, job_id, 0, fake) == []

    async def test_fr_d4_9_an_unsaved_strategy_is_skipped_without_a_call(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        job_id = await env.request_idea(sid)
        await sql(env.c.engine, "UPDATE strategies SET saved_at = NULL")
        registry, fake = registry_for(env.c.engine, one_idea())
        await env.run_idea(registry)
        (after,) = await self._skipped(env, sid, job_id, 0, fake)
        assert after["idea"] == "Old idea"

    async def test_fr_d4_9_a_slot_that_started_before_the_job_is_skipped_without_a_call(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        job_id = await env.request_idea(sid)
        monkeypatch.setattr(cal(), "now", lambda: day(5, 19))
        registry, fake = registry_for(env.c.engine, one_idea())
        await env.run_idea(registry)
        (after,) = await self._skipped(env, sid, job_id, 0, fake)
        assert after["idea"] == "Old idea"

    # --- AC10, AC11: add a slot ------------------------------------------------------------

    def _new(self, **changes: Any) -> dict[str, Any]:
        return {
            "platform": "instagram",
            "starts_at": iso(day(9)),
            "pillar": "Food tips",
            "format": "carousel",
            "idea": "Our new autumn menu",
            **changes,
        }

    async def test_fr_d4_10_a_slot_is_added_with_no_why_now_and_the_season(self, env: Env) -> None:
        await env.ready()
        r = await env.add(self._new())
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["platform"] == "instagram"
        assert parse(body["starts_at"]) == day(9)
        assert (body["pillar"], body["format"], body["idea"]) == (
            "Food tips",
            "carousel",
            "Our new autumn menu",
        )
        assert body["why_now"] == ""
        assert body["cites"] == {"kind": "season", "label": "winter"}
        assert body["post_id"] is None
        row = await env.slot(uuid.UUID(body["id"]))
        assert row["job_id"] is None
        assert (row["why_now"], row["cites_kind"], row["cites_label"]) == ("", "season", "winter")
        got = (await env.calendar()).json()["slots"]
        assert [s["id"] for s in got] == [body["id"]]

    async def test_fr_d4_10_the_pillar_is_matched_normalised_and_stored_as_saved(
        self, env: Env
    ) -> None:
        await env.ready()
        r = await env.add(self._new(pillar=" FOOD  tips "))
        assert r.status_code == 201, r.text
        assert r.json()["pillar"] == "Food tips"
        assert (await env.slot(uuid.UUID(r.json()["id"])))["pillar"] == "Food tips"

    async def test_fr_d4_10_the_season_is_the_one_of_the_local_day_in_the_hemisphere(
        self, env: Env
    ) -> None:
        await env.ready("Australia/Sydney", country="AU")
        # 1 March 09:00 in Sydney (UTC+11) is 28 February 22:00 UTC.
        r = await env.add(self._new(starts_at="2027-02-28T22:00:00Z"))
        assert r.status_code == 201, r.text
        assert r.json()["cites"] == {"kind": "season", "label": "autumn"}

    async def test_fr_d4_10_an_added_slot_may_be_moved_and_deleted(self, env: Env) -> None:
        await env.ready()
        sid = (await env.add(self._new())).json()["id"]
        r = await env.patch(sid, {"starts_at": iso(day(11))})
        assert r.status_code == 200, r.text
        assert (await env.delete(sid)).status_code == 204

    @pytest.mark.parametrize(
        ("changes", "code"),
        [
            ({"platform": "linkedin"}, "unknown_platform"),
            ({"pillar": "Nonsense"}, "unknown_pillar"),
            ({"platform": "gbp", "format": "video"}, "invalid_format"),
            ({"platform": "gbp", "format": "carousel"}, "invalid_format"),
            ({"starts_at": iso(NOW)}, "invalid_slot_time"),
            ({"starts_at": iso(NOW + timedelta(days=367))}, "invalid_slot_time"),
            ({"starts_at": "0001-01-01T00:00:00Z"}, "invalid_slot_time"),
            ({"starts_at": "9999-12-31T23:59:59Z"}, "invalid_slot_time"),
        ],
        ids=[
            "platform",
            "pillar",
            "gbp_video",
            "gbp_carousel",
            "now",
            "367_days",
            "year_1",
            "year_9999",
        ],
    )
    async def test_fr_d4_11_a_rule_refusal_is_422_and_writes_nothing(
        self, changes: dict[str, Any], code: str, env: Env
    ) -> None:
        await env.ready()
        before = await env.state()
        await env.refused(await env.add(self._new(**changes)), 422, code, before)

    @pytest.mark.parametrize(
        "changes",
        [
            {"idea": "x" * 121},
            {"idea": "bad\x00idea"},
            {"idea": "   "},
            {"idea": ""},
            {"pillar": "p" * 41},
            {"pillar": ""},
            {"pillar": "bad\x07pillar"},
            {"surprise": 1},
            {"starts_at": "2027-01-13T18:00:00"},
            {"format": "story"},
            {"platform": "tiktok"},
        ],
        ids=[
            "idea_121",
            "idea_nul",
            "idea_blank",
            "idea_empty",
            "pillar_41",
            "pillar_empty",
            "pillar_ctrl",
            "extra",
            "naive_time",
            "format",
            "platform",
        ],
    )
    async def test_fr_d4_11_a_bad_body_is_a_validation_error_and_writes_nothing(
        self, changes: dict[str, Any], env: Env
    ) -> None:
        await env.ready()
        before = await env.state()
        r = await env.add(self._new(**changes))
        await env.refused(r, 422, "validation_error", before)

    async def test_fr_d4_11_limits_are_inclusive(self, env: Env) -> None:
        await env.ready()
        r = await env.add(self._new(idea="i" * 120))
        assert r.status_code == 201, r.text

    async def test_fr_d4_11_a_too_close_time_is_409(self, env: Env) -> None:
        await env.ready()
        await env.add_slot(day(9))
        before = await env.state()
        for at in (day(9), day(9, 19, 59), day(9, 16, 1)):
            r = await env.add(self._new(starts_at=iso(at)))
            await env.refused(r, 409, "slot_too_close", before)
        assert (await env.add(self._new(starts_at=iso(day(9, 20))))).status_code == 201
        assert (
            await env.add(self._new(starts_at=iso(day(9)), platform="facebook"))
        ).status_code == 201

    async def test_fr_d4_11_the_strategy_is_checked_first(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        before = await env.state()
        r = await env.add(self._new(platform="linkedin", pillar="Nonsense"))
        await env.refused(r, 409, "strategy_not_saved", before)
        r = await env.add(self._new())
        await env.refused(r, 409, "strategy_not_saved", before)

    async def test_fr_d4_11_the_rules_run_in_order(self, env: Env) -> None:
        await env.ready()
        before = await env.state()
        # platform before pillar before format before time.
        bad = {"platform": "linkedin", "pillar": "Nonsense", "starts_at": iso(NOW)}
        await env.refused(await env.add(self._new(**bad)), 422, "unknown_platform", before)
        bad = {"pillar": "Nonsense", "platform": "gbp", "format": "video", "starts_at": iso(NOW)}
        await env.refused(await env.add(self._new(**bad)), 422, "unknown_pillar", before)
        bad = {"platform": "gbp", "format": "video", "starts_at": iso(NOW)}
        await env.refused(await env.add(self._new(**bad)), 422, "invalid_format", before)

    async def test_fr_d4_11_a_foreign_brand_is_404(self, env: Env) -> None:
        await env.ready()
        async with other_workspace(env.c) as ws:
            foreign = await make_brand(env.c.engine, ws, HOME)
            r = await env.client.post(
                f"/v1/brands/{foreign}/calendar/slots",
                json=self._new(),
                headers=as_(env.token),
            )
        assert r.status_code == 404, r.text
        assert err(r) == "brand_not_found"

    # --- AC12: delete ----------------------------------------------------------------------

    async def test_fr_d4_12_delete_removes_an_editable_slot(self, env: Env) -> None:
        await env.ready()
        sid = await env.add_slot(day(5))
        other = await env.add_slot(day(6))
        r = await env.delete(sid)
        assert r.status_code == 204, r.text
        assert r.content == b""
        assert await rows(env.c.engine, "SELECT id FROM calendar_slots WHERE id = :i", i=sid) == []
        assert await env.slot(other)
        assert (await env.delete(sid)).status_code == 404

    async def test_fr_d4_12_delete_works_without_a_strategy(self, env: Env) -> None:
        sid = await env.add_slot(day(5))
        assert (await env.delete(sid)).status_code == 204

    # --- AC13: post_id ---------------------------------------------------------------------

    async def test_fr_d4_13_the_calendar_lists_the_post_id(self, env: Env) -> None:
        await env.ready()
        bare = await env.add_slot(day(5))
        written = await env.add_slot(day(6))
        await env.add_post(written)
        post_id = await scalar(env.c.engine, "SELECT id FROM posts WHERE slot_id = :s", s=written)
        r = await env.calendar()
        assert r.status_code == 200, r.text
        by_id = {s["id"]: s for s in r.json()["slots"]}
        assert by_id[str(bare)]["post_id"] is None
        assert by_id[str(written)]["post_id"] == str(post_id)
        assert "post_id" in by_id[str(bare)]

    async def test_fr_d4_the_calendar_lists_each_posts_status(self, env: Env) -> None:
        bare = await env.add_slot(day(5))
        written = await env.add_slot(day(6))
        await env.add_post(written)
        for status in ("needs_review", "published"):
            await sql(env.c.engine, "UPDATE posts SET status = :s", s=status)
            by_id = {s["id"]: s["post_status"] for s in (await env.calendar()).json()["slots"]}
            assert by_id == {str(bare): None, str(written): status}

    async def test_fr_e1_the_calendar_gives_the_brands_draft_hold(self, env: Env) -> None:
        assert (await env.calendar()).json()["drafts_held_until"] is None
        until = datetime(2027, 1, 8, 9, 30, tzinfo=UTC)
        await sql(env.c.engine, "UPDATE brands SET drafts_held_until = :u", u=until)
        assert parse((await env.calendar()).json()["drafts_held_until"]) == until
