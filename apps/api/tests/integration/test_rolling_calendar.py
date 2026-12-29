"""The weather in the calendar (FR-D6) and the top-up of autopilot brands' calendars (FR-D5)."""

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from functools import partial
from typing import Any

import pytest

from app.providers.weather.base import WeatherError, WeatherProvider
from app.services.strategy import calendar
from tests.helpers import as_, make_worker, sql
from tests.integration.test_calendar import Env, canned_ideas, env, gen_jobs, handler, rows
from tests.integration.test_calendar import registry_for as registry_of

__all__ = ["env"]

RAIN = "Rain, 8 to 12 °C"


class Weather(WeatherProvider):
    def __init__(self, fails: Exception | None = None) -> None:
        self.fails = fails
        self.asked: list[tuple[str, str | None]] = []

    async def outlook(self, place: str, country: str | None) -> dict[date, str]:
        self.asked.append((place, country))
        if self.fails:
            raise self.fails
        today = datetime.now(UTC).date()
        return {today + timedelta(days=n): RAIN for n in range(7)}


async def run(env: Env, weather: Weather, *outputs: Any) -> Any:
    registry, fake = registry_of(env.c.engine, *outputs)
    await sql(
        env.c.engine,
        "UPDATE jobs SET status = 'succeeded' WHERE type <> 'calendar_generation'"
        " AND status = 'queued'",
    )
    run_it = partial(handler().run, registry=registry, weather=weather)
    assert await make_worker(env.c.engine, handlers={"calendar_generation": run_it}).run_once()
    return fake


def asked_slots(fake: Any) -> list[dict[str, Any]]:
    slots: list[dict[str, Any]] = json.loads(fake.calls[0]["prompt"].split("\n", 1)[1])["slots"]
    return slots


class TestFR_D6:
    async def test_fr_d6_the_near_slots_get_the_weather_and_cite_it(self, env: Env) -> None:
        await env.ready()
        await env.generate()
        ideas = [{**i, "weather": True} for i in canned_ideas(16)]
        weather = Weather()
        fake = await run(env, weather, json.dumps({"ideas": ideas}))
        assert len(weather.asked) == 1
        until = (datetime.now(UTC).date() + timedelta(days=7)).isoformat()
        for s in asked_slots(fake):
            assert s["weather"] == (RAIN if s["date"] < until else None)
        r = await env.req("GET", "/calendar")
        cites = [s["cites"] for s in r.json()["slots"]]
        assert {"kind": "weather", "label": RAIN} in cites
        assert {c["kind"] for c in cites} <= {"holiday", "weather", "season"}
        assert all(c["label"] == RAIN for c in cites if c["kind"] == "weather")

    @pytest.mark.parametrize("error", [WeatherError("refused"), OverflowError()])
    async def test_fr_d6_a_calendar_never_waits_for_the_weather(
        self, env: Env, error: Exception
    ) -> None:
        await env.ready()
        await env.generate()
        fake = await run(env, Weather(error))
        assert all(s["weather"] is None for s in asked_slots(fake))
        assert await env.slots()

    async def test_fr_d6_a_moved_slot_drops_the_old_days_weather(self, env: Env) -> None:
        await env.ready()
        await env.generate()
        await run(env, Weather())
        await sql(
            env.c.engine, "UPDATE calendar_slots SET cites_kind = 'weather', cites_label = 'Rain'"
        )
        (slot, *_) = (await env.req("GET", "/calendar")).json()["slots"]
        to = datetime.now(UTC) + timedelta(days=40)
        r = await env.client.patch(
            f"/v1/calendar-slots/{slot['id']}",
            json={"starts_at": to.isoformat()},
            headers=as_(env.token),
        )
        assert r.status_code == 200, r.text
        assert r.json()["slot"]["cites"]["kind"] == "season"
        assert r.json()["slot"]["why_now"] == ""


async def autopilot(env: Env, **changes: Any) -> None:
    await env.ready()
    await env.save_strategy(autopilot=True, **changes)
    await sql(env.c.engine, "UPDATE jobs SET status = 'succeeded' WHERE status = 'queued'")


async def ahead(env: Env) -> timedelta:
    (row,) = await rows(env.c.engine, "SELECT max(starts_at) AS last FROM calendar_slots")
    last: datetime = row["last"]
    return last - datetime.now(UTC)


class TestFR_D5:
    async def test_fr_d5_an_autopilot_brand_always_has_two_weeks_planned(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await autopilot(env)
        assert await calendar.top_up(env.c.engine) == 1
        assert await calendar.top_up(env.c.engine) == 0  # one waits already
        await run(env, Weather())
        assert await ahead(env) > timedelta(days=21)
        assert await calendar.top_up(env.c.engine) == 0

        before = {s["starts_at"] for s in await env.slots()}
        # The last slot is at most 28 days ahead, so from 15 days on none is two weeks away.
        later = datetime.now(UTC) + timedelta(days=15)
        monkeypatch.setattr(calendar, "now", lambda: later)
        assert await calendar.top_up(env.c.engine) == 1
        job = (await gen_jobs(env.c.engine))[-1]
        last = max(before).date()
        assert date.fromisoformat(job["payload"]["starts_on"]) == last + timedelta(days=1)
        await run(env, Weather())
        after = {s["starts_at"] for s in await env.slots()}
        assert before < after
        assert max(after) - later > timedelta(days=21)

    async def test_fr_d5_a_top_up_keeps_the_slots_someone_made(self, env: Env) -> None:
        await autopilot(env)
        mine = datetime.now(UTC) + timedelta(days=24)
        body = {
            "platform": "instagram",
            "starts_at": mine.isoformat(),
            "pillar": (await env.req("GET", "/strategy")).json()["pillars"][0]["name"],
            "idea": "My own idea",
            "format": "image",
        }
        r = await env.req("POST", "/calendar/slots", json=body)
        assert r.status_code == 201, r.text
        assert await calendar.top_up(env.c.engine) == 1
        await run(env, Weather())
        assert "My own idea" in {s["idea"] for s in await env.slots()}
        assert len(await env.slots()) > 1

    async def test_fr_d5_only_saved_autopilot_strategies_are_topped_up(self, env: Env) -> None:
        await autopilot(env)
        await env.save_strategy(autopilot=False)
        assert await calendar.top_up(env.c.engine) == 0
        await env.save_strategy(autopilot=True)
        await sql(
            env.c.engine,
            "UPDATE workspaces SET delete_after = now() + interval '7 days' WHERE id = :w",
            w=env.c.workspace_id,
        )
        assert await calendar.top_up(env.c.engine) == 0
        await sql(env.c.engine, "UPDATE workspaces SET delete_after = NULL")
        await sql(env.c.engine, "UPDATE strategies SET saved_at = NULL")
        assert await calendar.top_up(env.c.engine) == 0

    async def test_fr_d5_a_calendar_someone_asks_for_replaces_a_waiting_top_up(
        self, env: Env
    ) -> None:
        await autopilot(env)
        await calendar.top_up(env.c.engine)
        (top_up,) = [j for j in await gen_jobs(env.c.engine) if "replace" in j["payload"]]
        asked = (await env.generate()).json()
        assert asked["job_id"] != str(top_up["id"])
        assert (await env.generate()).json()["job_id"] == asked[
            "job_id"
        ]  # a second click shares it
        found = {str(j["id"]): j["status"] for j in await gen_jobs(env.c.engine)}
        assert (found[str(top_up["id"])], found[asked["job_id"]]) == ("cancelled", "queued")

    async def test_fr_d5_a_running_top_up_stops_when_someone_asks_for_a_calendar(
        self, env: Env
    ) -> None:
        await autopilot(env)
        await calendar.top_up(env.c.engine)

        class Asks(Weather):
            async def outlook(self, place: str, country: str | None) -> dict[date, str]:
                await env.generate()
                return {}

        await run(env, Asks())
        assert await env.slots() == []
        statuses = [j["status"] for j in await gen_jobs(env.c.engine)]
        assert statuses[-2:] == ["cancelled", "queued"]

    async def test_fr_d5_a_top_up_does_nothing_once_autopilot_is_off(self, env: Env) -> None:
        await autopilot(env)
        await calendar.top_up(env.c.engine)
        await env.save_strategy(autopilot=False)
        fake = await run(env, Weather())
        assert (fake.calls, await env.slots()) == ([], [])

    async def test_fr_d5_a_failed_top_up_is_tried_again_the_next_day(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await autopilot(env)
        assert await calendar.top_up(env.c.engine) == 1
        await sql(env.c.engine, "UPDATE jobs SET status = 'dead' WHERE status = 'queued'")
        assert await calendar.top_up(env.c.engine) == 0
        tomorrow = datetime.now(UTC) + timedelta(days=1)
        monkeypatch.setattr(calendar, "now", lambda: tomorrow)
        assert await calendar.top_up(env.c.engine) == 1
        assert uuid.UUID((await gen_jobs(env.c.engine))[-1]["payload"]["brand_id"]) == env.brand_id
