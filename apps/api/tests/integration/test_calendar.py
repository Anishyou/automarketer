import importlib
import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from typing import Any

import holidays
import httpx
import pytest
from dateutil.zoneinfo import get_zonefile_instance
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from tests.conftest import Committed
from tests.helpers import as_, client_for, job_row, make_app, make_worker, sql
from tests.integration.test_brand_profile import profile, seed
from tests.integration.test_crawl_job import HOME, make_brand, other_workspace

MARKER = "EVIDENCE-ONLY-MARKER"
COLS = "platform, starts_at, pillar, format, idea, why_now, cites_kind, cites_label"


def fake_mod() -> Any:
    return importlib.import_module("app.providers.text.fake")


def cal() -> Any:
    return importlib.import_module("app.services.strategy.calendar")


def registry_for(engine: AsyncEngine, *script: Any) -> tuple[Any, Any]:
    reg = importlib.import_module("app.providers.registry")
    fake = fake_mod().FakeTextProvider(list(script))
    registry = reg.ProviderRegistry(
        engine, text_providers={"fake": fake}, default=reg.Route("fake", "fake")
    )
    return registry, fake


def handler() -> Any:
    return importlib.import_module("app.workers.handlers.calendar_generation")


def strategy_body(**changes: Any) -> dict[str, Any]:
    """The AC 1 strategy: propose(CANNED profile) with the 5 CANNED pillars."""
    brands = importlib.import_module("app.domain.brands")
    prof = brands.BrandProfile.model_validate(json.loads(fake_mod().CANNED["BrandProfile"]))
    f = importlib.import_module("app.services.strategy.strategies").propose(prof)
    pillars = json.loads(fake_mod().CANNED["ContentPillars"])["pillars"]
    body = {**f.model_dump(mode="json"), "pillars": pillars, "autopilot": False}
    return {**body, **changes}


def canned_ideas(n: int) -> list[dict[str, Any]]:
    model = cal().ideas_model(n)
    out: list[dict[str, Any]] = json.loads(fake_mod().CANNED["CalendarIdeas"](model))["ideas"]
    return out


def next_monday(days_ahead: int = 2) -> date:
    d = datetime.now(UTC).date() + timedelta(days=days_ahead)
    return d + timedelta(days=-d.weekday() % 7)


async def scalar(engine: AsyncEngine, q: str, **p: Any) -> Any:
    async with engine.connect() as conn:
        return (await conn.execute(text(q), p)).scalar_one()


async def rows(engine: AsyncEngine, q: str, **p: Any) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        return [dict(r._mapping) for r in await conn.execute(text(q), p)]


async def gen_jobs(engine: AsyncEngine) -> list[dict[str, Any]]:
    return await rows(engine, "SELECT * FROM jobs WHERE type = 'calendar_generation' ORDER BY id")


class Env:
    def __init__(
        self, c: Committed, client: httpx.AsyncClient, token: str, brand_id: uuid.UUID
    ) -> None:
        self.c, self.client, self.token, self.brand_id = c, client, token, brand_id

    @property
    def url(self) -> str:
        return f"/v1/brands/{self.brand_id}"

    async def req(
        self, method: str, path: str, token: str | None = None, **kw: Any
    ) -> httpx.Response:
        return await self.client.request(
            method, self.url + path, headers=as_(token or self.token), **kw
        )

    async def patch(self, body: dict[str, Any], token: str | None = None) -> httpx.Response:
        return await self.client.patch(self.url, json=body, headers=as_(token or self.token))

    async def save_strategy(self, **changes: Any) -> None:
        r = await self.req("PUT", "/strategy", json=strategy_body(**changes))
        assert r.status_code == 200, r.text

    async def ready(self, tz: str = "UTC", **settings: Any) -> None:
        """Profile, saved strategy and brand settings."""
        await seed(self.c, self.brand_id, profile())
        await self.save_strategy()
        r = await self.patch({"timezone": tz, **settings})
        assert r.status_code == 200, r.text

    async def generate(self, token: str | None = None, **body: Any) -> httpx.Response:
        return await self.req("POST", "/calendar/generate", token=token, json=body)

    async def run(self, registry: Any) -> None:
        # Only the job under test may be claimable (lessons, 013).
        await sql(
            self.c.engine,
            "UPDATE jobs SET status = 'succeeded' WHERE type <> 'calendar_generation'"
            " AND status = 'queued'",
        )
        worker = make_worker(
            self.c.engine,
            handlers={"calendar_generation": partial(handler().run, registry=registry)},
        )
        assert await worker.run_once() is True

    async def slots(self) -> list[dict[str, Any]]:
        return await rows(
            self.c.engine,
            f"SELECT {COLS} FROM calendar_slots ORDER BY starts_at, platform",  # noqa: S608
        )

    async def brand_row(self) -> dict[str, Any]:
        q = "SELECT timezone, country, region FROM brands WHERE id = :i"
        return (await rows(self.c.engine, q, i=self.brand_id))[0]


@pytest.fixture
async def env(committed: Committed) -> AsyncIterator[Env]:
    app = make_app()

    async def override() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(committed.engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[importlib.import_module("app.db.session").get_db] = override
    async with client_for(app) as client:
        client.base_url = httpx.URL("https://test")
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        yield Env(committed, client, await committed.sign_in("editor"), brand_id)


class TestFR_D3:
    async def test_fr_d3_8_post_queues_one_job_and_reuses_it(self, env: Env) -> None:
        await env.ready()
        start = (datetime.now(UTC).date() + timedelta(days=3)).isoformat()
        r = await env.generate(starts_on=start)
        assert r.status_code == 202, r.text
        b = r.json()
        assert set(b) == {"brand_id", "job_id", "weeks"}
        assert b["weeks"] == 4
        assert b["brand_id"] == str(env.brand_id)
        row = await job_row(env.c.engine, uuid.UUID(b["job_id"]))
        assert row["type"] == "calendar_generation"
        assert row["max_attempts"] == 1
        assert row["payload"] == {"brand_id": str(env.brand_id), "starts_on": start, "weeks": 4}
        assert (await env.generate()).json()["job_id"] == b["job_id"]
        await sql(
            env.c.engine,
            "UPDATE jobs SET status = 'running', cancel_requested = true WHERE id = :i",
            i=uuid.UUID(b["job_id"]),
        )
        assert (await env.generate()).json()["job_id"] != b["job_id"]
        assert len(await gen_jobs(env.c.engine)) == 2

    async def test_fr_d3_8_default_start_is_tomorrow_in_the_brand_zone(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await env.ready("Pacific/Kiritimati")
        # At 12:00 UTC it is already the next day in Kiritimati (UTC+14), so the brand's tomorrow
        # is two UTC days ahead and a UTC-based start would differ.
        today = datetime.now(UTC).date()
        monkeypatch.setattr(cal(), "now", lambda: datetime.combine(today, time(12), UTC))
        tomorrow = today + timedelta(days=2)
        r = await env.generate()
        assert r.status_code == 202, r.text
        row = await job_row(env.c.engine, uuid.UUID(r.json()["job_id"]))
        assert row["payload"]["starts_on"] == tomorrow.isoformat()
        assert row["payload"]["weeks"] == 4

    async def _window_env(self, env: Env, monkeypatch: pytest.MonkeyPatch) -> tuple[date, Any]:
        """Brand in Kiritimati, clock at 12:00 UTC: local today is the UTC day + 1."""
        await env.ready("Pacific/Kiritimati")
        utc_today = datetime.now(UTC).date()
        monkeypatch.setattr(cal(), "now", lambda: datetime.combine(utc_today, time(12), UTC))
        return utc_today + timedelta(days=1), get_zonefile_instance().get("Pacific/Kiritimati")

    async def test_fr_d3_default_window_is_tomorrow_through_tomorrow_plus_27(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        today, tz = await self._window_env(env, monkeypatch)
        tomorrow = today + timedelta(days=1)
        ids = await self._insert_window_slots(env, tomorrow, tz, today)
        r = await env.req("GET", "/calendar")
        assert r.status_code == 200, r.text
        assert [s["id"] for s in r.json()["slots"]] == [ids["tomorrow"], ids["last"]]

    async def _insert_window_slots(
        self, env: Env, tomorrow: date, tz: Any, today: date
    ) -> dict[str, str]:
        def local(day: date, hour: int) -> datetime:
            return datetime.combine(day, time(hour), tz).astimezone(UTC)

        spec = {
            "today": local(today, 12),
            "tomorrow": local(tomorrow, 0),
            "last": local(tomorrow + timedelta(days=27), 23),
            "after": local(tomorrow + timedelta(days=28), 0),
        }
        slot_cls = importlib.import_module("app.domain.calendar").CalendarSlot
        made = {
            k: slot_cls(
                workspace_id=env.c.workspace_id,
                brand_id=env.brand_id,
                platform="instagram",
                starts_at=at,
                pillar=k,
                format="image",
                idea=f"{k} idea",
                why_now=k,
                cites_kind="season",
                cites_label="winter",
            )
            for k, at in spec.items()
        }
        async with AsyncSession(env.c.engine, expire_on_commit=False) as s:
            s.add_all(made.values())
            await s.commit()
            return {k: str(v.id) for k, v in made.items()}

    async def test_fr_d3_default_window_matches_default_generation(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        today, tz = await self._window_env(env, monkeypatch)
        tomorrow = today + timedelta(days=1)
        six = [{"name": f"P{i}", "angles": ["a"]} for i in range(6)]
        daily = {"per_week": 7, "auto": True, "days": [], "time": "18:00"}
        await env.save_strategy(pillars=six, cadence={"instagram": daily})
        r = await env.generate()
        assert r.status_code == 202, r.text
        job_id = uuid.UUID(r.json()["job_id"])
        registry, _ = registry_for(env.c.engine)
        await env.run(registry)
        got = (await env.req("GET", "/calendar")).json()["slots"]
        assert len(got) == 28
        days = [datetime.fromisoformat(s["starts_at"]).astimezone(tz).date() for s in got]
        assert days[0] == tomorrow
        assert days[-1] == tomorrow + timedelta(days=27)
        assert len(got) == (await job_row(env.c.engine, job_id))["result"]["slots"]
        ids = {s["id"] for s in got}
        explicit = await env.req("GET", f"/calendar?from={tomorrow}&to={tomorrow + timedelta(28)}")
        assert {s["id"] for s in explicit.json()["slots"]} == ids
        stored = await rows(
            env.c.engine, "SELECT id FROM calendar_slots WHERE brand_id = :b", b=env.brand_id
        )
        assert {str(x["id"]) for x in stored} == ids

    async def test_fr_d3_default_window_lone_bounds(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        today, tz = await self._window_env(env, monkeypatch)
        tomorrow = today + timedelta(days=1)
        ids = await self._insert_window_slots(env, tomorrow, tz, today)

        async def get(query: str) -> httpx.Response:
            return await env.req("GET", f"/calendar?{query}")

        def day(n: int) -> date:
            return tomorrow + timedelta(days=n)

        r = await get(f"from={today}")
        assert r.status_code == 200, r.text
        assert [s["id"] for s in r.json()["slots"]] == [
            ids["today"],
            ids["tomorrow"],
            ids["last"],
        ]
        r = await get(f"from={day(27)}")
        assert [s["id"] for s in r.json()["slots"]] == [ids["last"]]
        r = await get(f"from={day(28)}")
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "invalid_range"
        assert (await get(f"from={day(-64)}")).status_code == 200
        r = await get(f"from={day(-65)}")
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "invalid_range"
        r = await get(f"to={day(1)}")
        assert r.status_code == 200, r.text
        assert [s["id"] for s in r.json()["slots"]] == [ids["tomorrow"]]
        r = await get(f"to={tomorrow}")
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "invalid_range"

    async def test_fr_d3_9_no_strategy_is_409(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        r = await env.generate()
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "strategy_not_saved"
        assert await gen_jobs(env.c.engine) == []

    async def test_fr_d3_9_proposed_strategy_is_409(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        await sql(
            env.c.engine,
            "INSERT INTO strategies (id, workspace_id, brand_id, fields, autopilot)"
            " VALUES (:i, :w, :b, CAST(:f AS jsonb), false)",
            i=uuid.uuid4(),
            w=env.c.workspace_id,
            b=env.brand_id,
            f=json.dumps({k: v for k, v in strategy_body().items() if k != "autopilot"}),
        )
        r = await env.generate()
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "strategy_not_saved"
        assert await gen_jobs(env.c.engine) == []

    async def test_fr_d3_9_no_profile_is_404(self, env: Env) -> None:
        await env.save_strategy()
        r = await env.generate()
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "profile_not_found"
        assert await gen_jobs(env.c.engine) == []

    async def test_fr_d3_9_start_today_is_invalid_start(self, env: Env) -> None:
        await env.ready()
        r = await env.generate(starts_on=datetime.now(UTC).date().isoformat())
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "invalid_start"
        assert await gen_jobs(env.c.engine) == []

    @pytest.mark.parametrize("days", [366, None])
    async def test_fr_d3_9_far_start_is_invalid_start(self, days: int | None, env: Env) -> None:
        await env.ready()
        tomorrow = datetime.now(UTC).date() + timedelta(days=1)
        start = date(9999, 12, 28) if days is None else tomorrow + timedelta(days=days)
        r = await env.generate(starts_on=start.isoformat())
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "invalid_start"
        assert await gen_jobs(env.c.engine) == []
        r = await env.generate(starts_on=(tomorrow + timedelta(days=365)).isoformat())
        assert r.status_code == 202, r.text

    @pytest.mark.parametrize("body", [{"weeks": 0}, {"weeks": 9}, {"surprise": 1}])
    async def test_fr_d3_9_bad_body_is_validation_error(
        self, body: dict[str, Any], env: Env
    ) -> None:
        await env.ready()
        r = await env.generate(**body)
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "validation_error"
        assert await gen_jobs(env.c.engine) == []

    async def test_fr_d3_9_foreign_brand_is_404(self, env: Env) -> None:
        async with other_workspace(env.c) as ws:
            foreign = await make_brand(env.c.engine, ws, HOME)
            r = await env.client.post(
                f"/v1/brands/{foreign}/calendar/generate", json={}, headers=as_(env.token)
            )
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "brand_not_found"
        assert await gen_jobs(env.c.engine) == []

    async def test_fr_d3_10_end_to_end_with_fake_providers(
        self, env: Env, fake_providers: Any
    ) -> None:
        data = profile()
        data["name"]["evidence"] = {"url": HOME, "snippet": MARKER}
        await seed(env.c, env.brand_id, data)
        await env.save_strategy()
        assert (await env.patch({"timezone": "Europe/London"})).status_code == 200
        start = next_monday()
        end = start + timedelta(days=28)
        job_id = (await env.generate(starts_on=start.isoformat())).json()["job_id"]
        await env.run(fake_providers)
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["status"] == "succeeded", row["error"]
        assert row["result"] == {"outcome": "generated", "slots": 16}
        n = await scalar(
            env.c.engine,
            "SELECT count(*) FROM usage_records WHERE job_id = :j",
            j=uuid.UUID(job_id),
        )
        assert n == 1
        r = await env.req("GET", f"/calendar?from={start}&to={end}")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["timezone"] == "Europe/London"
        assert body["brand_id"] == str(env.brand_id)
        got = body["slots"]
        assert len(got) == 16
        assert all(s["starts_at"].endswith("Z") for s in got)
        assert [s["starts_at"] for s in got] == sorted(s["starts_at"] for s in got)
        # The ideas follow the plan order: local date, then Platform order (GET sorts by time).
        london = get_zonefile_instance().get("Europe/London")
        plats = ["instagram", "facebook", "gbp", "linkedin"]
        planned = sorted(
            got,
            key=lambda s: (
                datetime.fromisoformat(s["starts_at"]).astimezone(london).date(),
                plats.index(s["platform"]),
            ),
        )
        assert [(s["idea"], s["why_now"]) for s in planned] == [
            (i["idea"], i["why_now"]) for i in canned_ideas(16)
        ]
        (call,) = fake_providers.text_providers["fake"].calls
        guide = importlib.import_module("app.services.strategy.verticals").guide_for("restaurant")
        assert guide.must[0] in call["prompt"]
        assert MARKER not in call["prompt"]
        assert call["output"] == "CalendarIdeas"

    async def test_fr_d3_12a_rerun_of_same_job_changes_nothing(self, env: Env) -> None:
        await env.ready()
        job_id = (await env.generate()).json()["job_id"]
        registry, fake = registry_for(env.c.engine)
        await env.run(registry)
        before = await rows(env.c.engine, "SELECT * FROM calendar_slots ORDER BY id")
        assert before
        await sql(
            env.c.engine,
            "UPDATE jobs SET status = 'queued', run_after = now() WHERE id = :i",
            i=uuid.UUID(job_id),
        )
        await env.run(registry)
        assert len(fake.calls) == 1
        assert await rows(env.c.engine, "SELECT * FROM calendar_slots ORDER BY id") == before
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["result"] == {"outcome": "generated", "slots": len(before)}

    async def test_fr_d3_12b_generating_twice_replaces_only_the_window(self, env: Env) -> None:
        await env.ready()
        start = next_monday(5)

        def slot(platform: str, day: date, hour: int, pillar: str) -> Any:
            return importlib.import_module("app.domain.calendar").CalendarSlot(
                workspace_id=env.c.workspace_id,
                brand_id=env.brand_id,
                platform=platform,
                starts_at=datetime.combine(day, datetime.min.time(), UTC) + timedelta(hours=hour),
                pillar=pillar,
                format="image",
                idea=f"{pillar} idea",
                why_now=pillar,
                cites_kind="season",
                cites_label="winter",
            )

        async def add(*rows: Any) -> None:
            async with AsyncSession(env.c.engine) as s:
                s.add_all(rows)
                await s.commit()

        # Kept: one before the window and one after it.
        await add(
            slot("facebook", start - timedelta(days=10), 19, "Old"),
            slot("facebook", start + timedelta(days=30), 19, "Later"),
        )
        registry, _ = registry_for(env.c.engine)
        jobs = []
        for _ in range(2):
            r = await env.generate(starts_on=start.isoformat())
            assert r.status_code == 202
            jobs.append(uuid.UUID(r.json()["job_id"]))
            await env.run(registry)
            if not _:
                first = await env.slots()
                # A slot in the window the new plan does not reproduce: the second run removes it.
                await add(slot("linkedin", start + timedelta(days=2), 10, "Stray"))
        assert jobs[0] != jobs[1]
        row = await job_row(env.c.engine, jobs[1])
        assert row["result"] == {"outcome": "generated", "slots": 16}
        second = await env.slots()
        assert len(second) == 18
        assert second == first
        for j, n in ((jobs[0], 0), (jobs[1], 16)):
            q = "SELECT count(*) FROM calendar_slots WHERE job_id = :j"
            assert await scalar(env.c.engine, q, j=j) == n
        assert {s["pillar"] for s in second} >= {"Old", "Later"}
        assert len(await gen_jobs(env.c.engine)) == 2

    async def test_fr_d3_12f_next_window_does_not_repeat_the_previous_day_pillar(
        self, env: Env
    ) -> None:
        await env.ready()
        six = [{"name": f"P{i}", "angles": ["a"]} for i in range(6)]
        daily = {"per_week": 7, "auto": True, "days": [], "time": "18:00"}
        await env.save_strategy(pillars=six, cadence={"instagram": daily})
        start = next_monday()
        registry, _ = registry_for(env.c.engine)
        for week in range(2):
            day = (start + timedelta(days=7 * week)).isoformat()
            assert (await env.generate(starts_on=day, weeks=1)).status_code == 202
            await env.run(registry)
        got = await env.slots()
        assert len(got) == 14
        pillars = [s["pillar"] for s in got]  # one slot a day, in date order
        assert all(a != b for a, b in zip(pillars, pillars[1:], strict=False))

    async def test_fr_d3_12c_strategy_saved_during_the_call_is_skipped(self, env: Env) -> None:
        await env.ready()
        registry, _ = registry_for(env.c.engine)
        first = (await env.generate()).json()["job_id"]
        await env.run(registry)
        before = await env.slots()
        assert len(before) == 16
        second = (await env.generate()).json()["job_id"]
        assert second != first
        registry, fake = registry_for(env.c.engine)
        complete_json = fake.complete_json

        async def save_then_complete(**kw: Any) -> Any:
            await env.save_strategy(objective="sales")
            return await complete_json(**kw)

        fake.complete_json = save_then_complete
        await env.run(registry)
        assert len(fake.calls) == 1
        row = await job_row(env.c.engine, uuid.UUID(second))
        assert row["status"] == "succeeded"
        assert row["result"] == {"outcome": "skipped"}
        assert await env.slots() == before
        n = await scalar(
            env.c.engine,
            "SELECT count(*) FROM calendar_slots WHERE job_id = :j",
            j=uuid.UUID(first),
        )
        assert n == 16

    async def test_fr_d3_12d_kept_slot_within_two_hours_drops_the_planned_one(
        self, env: Env
    ) -> None:
        await env.ready()
        await env.save_strategy(
            cadence={"instagram": {"per_week": 1, "auto": False, "days": ["mon"], "time": "00:30"}}
        )
        start = next_monday()
        kept = importlib.import_module("app.domain.calendar").CalendarSlot(
            workspace_id=env.c.workspace_id,
            brand_id=env.brand_id,
            platform="instagram",
            starts_at=datetime.combine(start, datetime.min.time(), UTC) - timedelta(minutes=30),
            pillar="Kept",
            format="image",
            idea="Kept idea",
            why_now="Kept",
            cites_kind="season",
            cites_label="winter",
        )
        async with AsyncSession(env.c.engine) as s:
            s.add(kept)
            await s.commit()
        job_id = (await env.generate(starts_on=start.isoformat())).json()["job_id"]
        registry, _ = registry_for(env.c.engine)
        await env.run(registry)
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["result"] == {"outcome": "generated", "slots": 3}
        got = await env.slots()
        assert len(got) == 4
        assert got[0]["pillar"] == "Kept"
        assert got[1]["starts_at"] == datetime.combine(
            start + timedelta(days=7), datetime.min.time(), UTC
        ) + timedelta(minutes=30)

    async def test_fr_d3_12e_cancel_ends_the_job_cancelled_with_no_slots(self, env: Env) -> None:
        await env.ready()
        job_id = (await env.generate()).json()["job_id"]
        registry, fake = registry_for(env.c.engine)
        complete_json = fake.complete_json

        async def cancel_then_complete(**kw: Any) -> Any:
            await sql(
                env.c.engine,
                "UPDATE jobs SET cancel_requested = true WHERE id = :i",
                i=uuid.UUID(job_id),
            )
            return await complete_json(**kw)

        fake.complete_json = cancel_then_complete
        await env.run(registry)
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["status"] == "cancelled"
        assert await env.slots() == []

    async def test_fr_a3_14_viewer_reads_but_cannot_generate_or_patch(self, env: Env) -> None:
        await env.ready()
        viewer = await env.c.sign_in("viewer")
        assert (await env.req("GET", "/calendar", token=viewer)).status_code == 200
        assert (await env.generate(token=viewer)).status_code == 403
        assert (await env.patch({"timezone": "Europe/Berlin"}, token=viewer)).status_code == 403
        assert (await env.patch({"country": "DE"}, token=viewer)).status_code == 403
        assert await gen_jobs(env.c.engine) == []
        assert await env.brand_row() == {"timezone": "UTC", "country": None, "region": None}


SEPTEMBER = datetime(2027, 9, 15, 12, tzinfo=UTC)


class TestFR_N1:
    @pytest.mark.parametrize(
        ("hold", "body", "weeks"),
        [
            (timedelta(days=7), {}, 5),
            (timedelta(days=7), {"weeks": 4}, 4),
            (timedelta(days=7), {"weeks": 2}, 2),
            (timedelta(0), {}, 4),
            (None, {}, 4),
        ],
        ids=["held", "held_explicit_4", "held_explicit_2", "hold_over", "never_held"],
    )
    async def test_fr_n1_a_held_brand_plans_a_week_more_unless_weeks_is_given(
        self,
        hold: timedelta | None,
        body: dict[str, Any],
        weeks: int,
        env: Env,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        await env.ready()
        monkeypatch.setattr(cal(), "now", lambda: SEPTEMBER)
        await sql(
            env.c.engine,
            "UPDATE brands SET drafts_held_until = :u",
            u=None if hold is None else SEPTEMBER + hold,
        )
        r = await env.generate(**body)
        assert r.status_code == 202, r.text
        assert r.json()["weeks"] == weeks
        registry, _ = registry_for(env.c.engine)
        await env.run(registry)
        days = {(s["starts_at"].date() - SEPTEMBER.date()).days for s in await env.slots()}
        assert min(days) >= 1
        assert 7 * (weeks - 1) < max(days) <= 7 * weeks
        assert any(29 <= d <= 35 for d in days) is (weeks == 5)
        if not body:  # the default range shows the whole default plan
            got = (await env.req("GET", "/calendar")).json()
            assert got["default_weeks"] == weeks
            assert len(got["slots"]) == len(await env.slots())


def early_may() -> tuple[date, str]:
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    # The Early May bank holiday; holidays names it "May Day".
    names = holidays.country_holidays("GB", years=[tomorrow.year, tomorrow.year + 1])
    return min((d, n) for d, n in names.items() if n == "May Day" and d >= tomorrow)


class TestFR_D6:
    async def test_fr_d6_11_holiday_slot_cites_the_holiday(self, env: Env) -> None:
        await env.ready("Europe/London", country="GB")
        day, name = early_may()
        job_id = (await env.generate(starts_on=day.isoformat(), weeks=1)).json()["job_id"]
        registry, fake = registry_for(env.c.engine)
        await env.run(registry)
        assert (await job_row(env.c.engine, uuid.UUID(job_id)))["status"] == "succeeded"
        got = (await env.req("GET", f"/calendar?from={day}&to={day + timedelta(days=7)}")).json()
        on_day = [s for s in got["slots"] if s["starts_at"].startswith(day.isoformat())]
        assert on_day
        assert on_day[0]["cites"] == {"kind": "holiday", "label": name}
        prompt = fake.calls[0]["prompt"]
        data, _ = json.JSONDecoder().raw_decode(prompt[prompt.index("{") :])
        entry = next(s for s in data["slots"] if s["date"] == day.isoformat())
        assert entry["holiday"] == name

    async def test_fr_d6_the_first_plan_of_a_german_brand_cites_a_national_holiday(
        self, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await env.ready("Europe/Berlin", country="DE")
        monkeypatch.setattr(cal(), "now", lambda: SEPTEMBER)
        await env.generate()
        registry, _ = registry_for(env.c.engine)
        await env.run(registry)
        cited = [s for s in await env.slots() if s["cites_kind"] == "holiday"]
        assert cited
        assert {(s["starts_at"].date(), s["cites_label"]) for s in cited} == {
            (date(2027, 10, 3), "Tag der Deutschen Einheit")
        }

    @pytest.mark.parametrize(
        ("country", "season"), [("AU", "spring"), ("DE", "autumn"), (None, "autumn")]
    )
    async def test_fr_d6_an_australian_brand_gets_southern_seasons(
        self, country: str | None, season: str, env: Env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await env.ready(country=country)
        monkeypatch.setattr(cal(), "now", lambda: SEPTEMBER)
        await env.generate()
        registry, _ = registry_for(env.c.engine)
        await env.run(registry)
        cites = [s["cites_label"] for s in await env.slots() if s["cites_kind"] == "season"]
        assert set(cites) == {season}

    async def test_fr_d6_11_offer_index_cites_the_offer(self, env: Env) -> None:
        await env.ready()
        ideas = [
            {
                "idea": f"Idea {i}",
                "why_now": "Now",
                "offer": 0 if i == 0 else None,
                "weather": False,
            }
            for i in range(16)
        ]
        await env.generate()
        registry, _ = registry_for(env.c.engine, json.dumps({"ideas": ideas}))
        await env.run(registry)
        start = datetime.now(UTC).date()
        got = (
            await env.req("GET", f"/calendar?from={start}&to={start + timedelta(days=60)}")
        ).json()
        # The first planned slot may not be the earliest (a Thursday's facebook 19:00 comes
        # before its gbp 12:00 in plan order), so check the one offer citation and the rest.
        cites = [s["cites"] for s in got["slots"]]
        assert cites.count({"kind": "offer", "label": "Happy hour hand rolls"}) == 1
        assert sum(c["kind"] == "season" for c in cites) == 15

    async def test_fr_d6_11_offer_index_out_of_range_fails_the_job(self, env: Env) -> None:
        await env.ready()
        ideas = [
            {"idea": f"Idea {i}", "why_now": "Now", "offer": 5, "weather": False} for i in range(16)
        ]
        job_id = (await env.generate()).json()["job_id"]
        registry, _ = registry_for(env.c.engine, json.dumps({"ideas": ideas}))
        await env.run(registry)
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["status"] in ("failed", "dead")
        assert row["error"]["code"] == "provider_invalid_output"
        assert await env.slots() == []


class TestFR_H7:
    async def test_fr_h7_6_patch_sets_clears_and_keeps(self, env: Env) -> None:
        assert await env.brand_row() == {"timezone": "UTC", "country": None, "region": None}
        r = await env.patch({"timezone": "Europe/Berlin", "country": "DE", "region": "BY"})
        assert r.status_code == 200, r.text
        assert r.json() == {
            "id": str(env.brand_id),
            "website_url": HOME,
            "timezone": "Europe/Berlin",
            "country": "DE",
            "region": "BY",
            "digest": "daily",
            "quiet_hours": None,
            "brand_bar": False,
            "voice_example": None,
        }
        assert await env.brand_row() == {
            "timezone": "Europe/Berlin",
            "country": "DE",
            "region": "BY",
        }
        r = await env.patch({"country": "GB"})
        assert r.status_code == 200, r.text
        assert (r.json()["country"], r.json()["region"]) == ("GB", None)
        assert r.json()["timezone"] == "Europe/Berlin"
        assert (await env.patch({})).status_code == 200
        assert (await env.brand_row())["country"] == "GB"
        r = await env.patch({"country": None})
        assert (r.json()["country"], r.json()["region"]) == (None, None)
        assert await env.brand_row() == {
            "timezone": "Europe/Berlin",
            "country": None,
            "region": None,
        }

    @pytest.mark.parametrize(
        "body",
        [
            {"timezone": "Mars/Base"},
            {"timezone": "europe/london"},
            {"timezone": "UTC\u0000"},
            {"timezone": None},
            {"country": "gb"},
            {"country": "GBR"},
            {"country": "XX"},
            {"region": "BY"},
            {"country": "GB", "region": "ZZZ"},
            {"surprise": 1},
        ],
    )
    async def test_fr_h7_6_invalid_patch_is_422_and_changes_nothing(
        self, body: dict[str, Any], env: Env
    ) -> None:
        assert (await env.patch({"timezone": "Europe/Berlin", "country": "DE"})).status_code == 200
        before = await env.brand_row()
        r = await env.client.patch(
            env.url,
            content=json.dumps(body),
            headers={**as_(env.token), "content-type": "application/json"},
        )
        assert r.status_code == 422, r.text
        assert r.json()["error"]["code"] == "validation_error"
        assert await env.brand_row() == before

    async def test_fr_h7_6_foreign_brand_is_404(self, env: Env) -> None:
        async with other_workspace(env.c) as ws:
            foreign = await make_brand(env.c.engine, ws, HOME)
            r = await env.client.patch(
                f"/v1/brands/{foreign}", json={"timezone": "Europe/Berlin"}, headers=as_(env.token)
            )
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "brand_not_found"

    @pytest.mark.parametrize(
        "query",
        [
            "from=2027-01-10&to=2027-01-10",
            "from=2027-01-10&to=2027-01-09",
            "from=2027-01-10&to=2027-04-14",
            "from=9999-12-01&to=9999-12-02",
            "from=0001-01-01&to=0001-01-02",
            "from=1999-12-31&to=2000-01-02",
        ],
    )
    async def test_fr_h7_13_bad_range_is_422(self, query: str, env: Env) -> None:
        r = await env.req("GET", f"/calendar?{query}")
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "invalid_range"

    async def test_fr_h7_13_new_brand_has_utc_and_no_slots(self, env: Env) -> None:
        r = await env.req("GET", "/calendar")
        assert r.status_code == 200, r.text
        assert r.json() == {
            "brand_id": str(env.brand_id),
            "timezone": "UTC",
            "drafts_held_until": None,
            "default_weeks": 4,
            "slots": [],
        }


class TestFR_E1:
    async def test_fr_e1_8_regeneration_keeps_slots_that_have_a_post(self, env: Env) -> None:
        await env.ready()
        six = [{"name": f"P{i}", "angles": ["a"]} for i in range(6)]
        daily = {"per_week": 7, "auto": True, "days": [], "time": "18:00"}
        await env.save_strategy(pillars=six, cadence={"instagram": daily})
        start = next_monday()
        cal_mod = importlib.import_module("app.domain.calendar")

        def slot(platform: str, day: date, hour: int, pillar: str) -> Any:
            return cal_mod.CalendarSlot(
                workspace_id=env.c.workspace_id,
                brand_id=env.brand_id,
                platform=platform,
                starts_at=datetime.combine(day, time(hour), UTC),
                pillar=pillar,
                format="image",
                idea=f"{pillar} idea",
                why_now=pillar,
                cites_kind="season",
                cites_label="winter",
            )

        kept = slot("instagram", start + timedelta(days=1), 18, "P0")
        stray = slot("linkedin", start + timedelta(days=2), 10, "Stray")
        async with AsyncSession(env.c.engine, expire_on_commit=False) as s:
            s.add_all([kept, stray])
            await s.flush()
            s.add(
                importlib.import_module("app.domain.posts").Post(
                    workspace_id=env.c.workspace_id,
                    brand_id=env.brand_id,
                    slot_id=kept.id,
                    status="needs_review",
                )
            )
            await s.commit()
        kept_id, stray_id = kept.id, stray.id
        job_id = (await env.generate(starts_on=start.isoformat(), weeks=1)).json()["job_id"]
        registry, _ = registry_for(env.c.engine)
        await env.run(registry)
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["status"] == "succeeded", row["error"]
        got = await rows(env.c.engine, "SELECT * FROM calendar_slots ORDER BY starts_at")
        ids = {s["id"] for s in got}
        assert kept_id in ids
        assert stray_id not in ids
        q = "SELECT count(*) FROM posts WHERE slot_id = :s"
        assert await scalar(env.c.engine, q, s=kept_id) == 1
        new = [s for s in got if s["id"] != kept_id]
        assert row["result"] == {"outcome": "generated", "slots": len(new)}
        assert len(new) == 6  # seven daily slots, the one within 2 h of the kept slot dropped
        assert all(str(s["job_id"]) == job_id for s in new)
        kept_at = next(s["starts_at"] for s in got if s["id"] == kept_id)
        assert all(
            abs(s["starts_at"] - kept_at) >= timedelta(hours=2)
            for s in new
            if s["platform"] == "instagram"
        )
        # The days next to the kept slot do not repeat its pillar.
        for offset in (0, 2):
            day = start + timedelta(days=offset)
            on_day = [s for s in new if s["starts_at"].date() == day]
            assert on_day
            assert all(s["pillar"] != "P0" for s in on_day)
