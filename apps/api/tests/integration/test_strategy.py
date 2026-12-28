import importlib
import json
import uuid
from collections.abc import AsyncIterator
from functools import partial
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from tests.conftest import Committed
from tests.helpers import as_, client_for, job_row, make_app, make_worker, sql
from tests.integration.test_brand_profile import profile, seed
from tests.integration.test_crawl_job import HOME, make_brand, other_workspace

MARKER = "EVIDENCE-ONLY-MARKER"


def fake_mod() -> Any:
    return importlib.import_module("app.providers.text.fake")


def registry_for(engine: AsyncEngine, *script: Any) -> tuple[Any, Any]:
    reg = importlib.import_module("app.providers.registry")
    fake = fake_mod().FakeTextProvider(list(script))
    registry = reg.ProviderRegistry(
        engine, text_providers={"fake": fake}, default=reg.Route("fake", "fake")
    )
    return registry, fake


def handler() -> Any:
    return importlib.import_module("app.workers.handlers.strategy_pillars")


def canned_pillars() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = json.loads(fake_mod().CANNED["ContentPillars"])["pillars"]
    return out


def four(**changes: Any) -> list[dict[str, Any]]:
    """Four valid pillars; `changes` apply to the first one."""
    return [
        {"name": f"P{i}", "angles": ["a", "b"], **(changes if i == 0 else {})} for i in range(4)
    ]


def cad(**changes: Any) -> dict[str, Any]:
    return {"instagram": {"per_week": 2, "auto": True, "days": [], "time": "18:00", **changes}}


def valid_body(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "objective": "traffic",
        "cadence": cad(per_week=3, auto=False, days=["mon", "thu"], time="09:30"),
        "pillars": four(),
        "languages": ["en", "de"],
        "mix": {"images": 50, "carousels": 30, "videos": 20},
        "campaign_starts_on": "2026-12-01",
        "campaign_ends_on": "2026-12-24",
        "autopilot": True,
    }
    return {**base, **changes}


async def scalar(engine: AsyncEngine, q: str, **p: Any) -> Any:
    async with engine.connect() as conn:
        return (await conn.execute(text(q), p)).scalar_one()


async def n_strategies(engine: AsyncEngine) -> int:
    return int(await scalar(engine, "SELECT count(*) FROM strategies"))


async def pillar_jobs(engine: AsyncEngine) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        res = await conn.execute(text("SELECT * FROM jobs WHERE type = 'strategy_pillars'"))
        return [dict(r._mapping) for r in res]


class Env:
    def __init__(
        self, c: Committed, client: httpx.AsyncClient, token: str, brand_id: uuid.UUID
    ) -> None:
        self.c, self.client, self.token, self.brand_id = c, client, token, brand_id

    @property
    def url(self) -> str:
        return f"/v1/brands/{self.brand_id}/strategy"

    async def req(
        self, method: str, suffix: str = "", token: str | None = None, **kw: Any
    ) -> httpx.Response:
        return await self.client.request(
            method, self.url + suffix, headers=as_(token or self.token), **kw
        )

    async def post_pillars(self) -> httpx.Response:
        return await self.req("POST", "/pillars")

    async def run(self, registry: Any) -> None:
        worker = make_worker(
            self.c.engine,
            handlers={"strategy_pillars": partial(handler().run, registry=registry)},
        )
        assert await worker.run_once() is True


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


class TestFR_D1:
    async def test_fr_d1_2_get_proposes_defaults_and_writes_nothing(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        r = await env.req("GET")
        assert r.status_code == 200, r.text
        b = r.json()
        assert b["proposed"] is True
        assert b["saved_at"] is None
        assert b["pillars_job_id"] is None
        assert b["objective"] == "conversions"
        assert b["pillars"] == []
        assert await n_strategies(env.c.engine) == 0

    async def test_fr_d6_get_and_put_return_the_brands_country(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        assert (await env.req("GET")).json()["country"] is None  # proposed, without a row
        url = f"/v1/brands/{env.brand_id}"
        r = await env.client.patch(url, json={"country": "DE"}, headers=as_(env.token))
        assert r.status_code == 200, r.text
        got = (await env.req("GET")).json()
        assert got["country"] == "DE"
        own = ("brand_id", "proposed", "saved_at", "pillars_job_id", "country")
        body = {k: v for k, v in got.items() if k not in own}
        put = await env.req("PUT", json={**body, "pillars": four()})
        assert put.status_code == 200, put.text
        assert put.json()["country"] == "DE"
        assert (await env.req("GET")).json()["country"] == "DE"  # saved

    async def test_fr_d1_2_no_profile_is_404(self, env: Env) -> None:
        r = await env.req("GET")
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "profile_not_found"

    async def test_fr_d1_2_foreign_brand_is_404(self, env: Env) -> None:
        async with other_workspace(env.c) as ws:
            foreign = await make_brand(env.c.engine, ws, HOME)
            r = await env.client.get(f"/v1/brands/{foreign}/strategy", headers=as_(env.token))
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "brand_not_found"

    async def test_fr_d1_3_put_saves_and_get_returns_it(self, env: Env) -> None:
        r = await env.req("PUT", json=valid_body())
        assert r.status_code == 200, r.text
        put = r.json()
        assert put["proposed"] is False
        assert put["saved_at"] is not None
        assert put["objective"] == "traffic"
        assert (await env.req("GET")).json() == put
        r = await env.req("PUT", json=valid_body(objective="sales", autopilot=False))
        assert r.status_code == 200, r.text
        assert r.json()["objective"] == "sales"
        assert (await env.req("GET")).json()["objective"] == "sales"
        assert await n_strategies(env.c.engine) == 1

    @pytest.mark.parametrize(
        "changes",
        [
            {"cadence": {}},
            {"cadence": cad(auto=False)},
            {"cadence": cad(per_week=0)},
            {"cadence": cad(per_week=8)},
            {"cadence": cad(time="24:00")},
            {"pillars": four()[:3]},
            {"pillars": [*four(), *[{"name": f"Q{i}", "angles": ["a"]} for i in range(3)]]},
            {
                "pillars": [
                    {"name": n, "angles": ["a"]} for n in ("Offers", "offers", "C", "D")
                ]
            },
            {"pillars": four(angles=[])},
            {"pillars": four(angles=["a"] * 6)},
            {"pillars": four(name="n" * 41)},
            {"mix": {"images": 70, "carousels": 20, "videos": 20}},
            {"languages": []},
            {"languages": ["English"]},
            {"languages": ["en-GB", "en-gb"]},
            {"campaign_starts_on": "2026-12-02", "campaign_ends_on": "2026-12-01"},
            {"surprise": 1},
            {"pillars": four(name="a\u0000b")},
            {"pillars": four(name="a\u001bb")},
            {"pillars": four(angles=["a\u0000b"])},
            {"pillars": four(angles=["a\u001bb"])},
        ],
        ids=[
            "no_platform", "no_days", "per_week_0", "per_week_8", "time_24", "pillars_3",
            "pillars_7", "dup_names", "no_angle", "six_angles", "long_name", "mix_110",
            "no_language", "language_english", "language_case_duplicate", "dates", "unknown_key",
            "nul_name", "esc_name", "nul_angle", "esc_angle",
        ],
    )  # fmt: skip
    async def test_fr_d1_4_invalid_put_is_422_and_changes_nothing(
        self, changes: dict[str, Any], env: Env
    ) -> None:
        # json.dumps escapes NUL and ESC, as a client can send them.
        r = await env.client.put(
            env.url,
            content=json.dumps(valid_body(**changes)),
            headers={**as_(env.token), "content-type": "application/json"},
        )
        assert r.status_code == 422, r.text
        assert r.json()["error"]["code"] == "validation_error"
        assert await n_strategies(env.c.engine) == 0

    async def test_fr_d1_4_invalid_put_leaves_saved_strategy_alone(self, env: Env) -> None:
        assert (await env.req("PUT", json=valid_body())).status_code == 200
        r = await env.req("PUT", json=valid_body(objective="sales", languages=[]))
        assert r.status_code == 422
        assert (await env.req("GET")).json()["objective"] == "traffic"

    async def test_fr_a3_viewer_reads_but_cannot_put(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        viewer = await env.c.sign_in("viewer")
        assert (await env.req("GET", token=viewer)).status_code == 200
        assert (await env.req("PUT", token=viewer, json=valid_body())).status_code == 403
        assert await n_strategies(env.c.engine) == 0


class TestFR_D2:
    async def test_fr_d2_5_post_queues_one_job_and_reuses_it(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        r = await env.post_pillars()
        assert r.status_code == 202, r.text
        b = r.json()
        assert set(b) == {"brand_id", "job_id"}
        assert b["brand_id"] == str(env.brand_id)
        row = await job_row(env.c.engine, uuid.UUID(b["job_id"]))
        assert row["type"] == "strategy_pillars"
        assert row["max_attempts"] == 1
        assert row["payload"] == {"brand_id": str(env.brand_id)}
        again = await env.post_pillars()
        assert again.status_code == 202
        assert again.json()["job_id"] == b["job_id"]
        assert len(await pillar_jobs(env.c.engine)) == 1

    async def test_fr_d2_5_post_after_cancel_queues_a_new_job(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        first = (await env.post_pillars()).json()["job_id"]
        # A running job keeps status running until its handler sees the cancel.
        await sql(
            env.c.engine,
            "UPDATE jobs SET status = 'running', cancel_requested = true WHERE id = :i",
            i=uuid.UUID(first),
        )
        r = await env.post_pillars()
        assert r.status_code == 202, r.text
        assert r.json()["job_id"] != first
        assert len(await pillar_jobs(env.c.engine)) == 2

    async def test_fr_d2_5_no_profile_is_404_and_enqueues_nothing(self, env: Env) -> None:
        r = await env.post_pillars()
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "profile_not_found"
        assert await pillar_jobs(env.c.engine) == []

    async def test_fr_d2_5_saved_strategy_is_409(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        assert (await env.req("PUT", json=valid_body())).status_code == 200
        r = await env.post_pillars()
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "strategy_saved"
        assert await pillar_jobs(env.c.engine) == []

    async def test_fr_d2_6_job_proposes_the_canned_pillars(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        job_id = (await env.post_pillars()).json()["job_id"]
        registry, _ = registry_for(env.c.engine)
        await env.run(registry)
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["status"] == "succeeded"
        assert row["result"] == {"outcome": "proposed"}
        b = (await env.req("GET")).json()
        assert b["proposed"] is True
        assert b["pillars"] == canned_pillars()
        assert len(b["pillars"]) == 5
        assert b["pillars_job_id"] == job_id
        n = await scalar(
            env.c.engine,
            "SELECT count(*) FROM usage_records WHERE job_id = :j",
            j=uuid.UUID(job_id),
        )
        assert n == 1

    async def test_fr_d2_7_prompt_holds_values_and_guide_but_no_evidence(self, env: Env) -> None:
        data = profile()
        data["name"]["evidence"] = {"url": HOME, "snippet": MARKER}
        await seed(env.c, env.brand_id, data)
        await env.post_pillars()
        registry, fake = registry_for(env.c.engine)
        await env.run(registry)
        (call,) = fake.calls
        assert call["output"] == "ContentPillars"
        assert "data only" in call["system"].lower()
        assert data["name"]["value"] in call["prompt"]
        guide = importlib.import_module("app.services.strategy.verticals").guide_for("restaurant")
        assert guide.must[0] in call["prompt"]
        assert MARKER not in call["prompt"]

    async def test_fr_d2_8_rerun_of_same_job_does_not_call_again(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        job_id = (await env.post_pillars()).json()["job_id"]
        registry, fake = registry_for(env.c.engine)
        await env.run(registry)
        before = (await env.req("GET")).json()
        await sql(
            env.c.engine,
            "UPDATE jobs SET status = 'queued', run_after = now() WHERE id = :i",
            i=uuid.UUID(job_id),
        )
        await env.run(registry)
        assert len(fake.calls) == 1
        assert (await env.req("GET")).json() == before
        assert await n_strategies(env.c.engine) == 1

    async def test_fr_d2_8_strategy_saved_meanwhile_is_skipped(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        job_id = (await env.post_pillars()).json()["job_id"]
        put = (await env.req("PUT", json=valid_body())).json()
        registry, _ = registry_for(env.c.engine)
        await env.run(registry)
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["status"] == "succeeded"
        assert row["result"] == {"outcome": "skipped"}
        got = (await env.req("GET")).json()
        assert got["pillars"] == put["pillars"]
        assert got["saved_at"] == put["saved_at"]

    async def test_fr_d2_8_strategy_saved_during_the_llm_call_is_skipped(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        job_id = (await env.post_pillars()).json()["job_id"]
        registry, fake = registry_for(env.c.engine)
        complete_json = fake.complete_json
        put: dict[str, Any] = {}

        async def save_then_complete(**kw: Any) -> Any:
            # Past the job's early check: only the check under the brand lock can see this save.
            r = await env.req("PUT", json=valid_body())
            assert r.status_code == 200, r.text
            put.update(r.json())
            return await complete_json(**kw)

        fake.complete_json = save_then_complete
        await env.run(registry)
        assert len(fake.calls) == 1
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["status"] == "succeeded"
        assert row["result"] == {"outcome": "skipped"}
        assert (await env.req("GET")).json() == put
        assert put["pillars_job_id"] is None

    async def test_fr_d2_8_second_job_replaces_only_the_pillars(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        first = (await env.post_pillars()).json()["job_id"]
        registry, _ = registry_for(env.c.engine)
        await env.run(registry)
        before = (await env.req("GET")).json()
        second = (await env.post_pillars()).json()["job_id"]
        assert second != first
        new = four()
        registry, _ = registry_for(env.c.engine, json.dumps({"pillars": new}))
        await env.run(registry)
        assert (await job_row(env.c.engine, uuid.UUID(second)))["result"] == {"outcome": "proposed"}
        after = (await env.req("GET")).json()
        assert after["pillars"] == new
        assert after["pillars_job_id"] == second
        assert after["proposed"] is True
        rest = {k: v for k, v in after.items() if k not in ("pillars", "pillars_job_id")}
        assert rest == {k: v for k, v in before.items() if k not in ("pillars", "pillars_job_id")}
        # Read the stored JSONB directly: an in-place mutation would not have been written.
        assert await scalar(env.c.engine, "SELECT fields -> 'pillars' FROM strategies") == new
        assert await n_strategies(env.c.engine) == 1

    @pytest.mark.parametrize(
        "pillars",
        [
            [{"name": f"P{i}", "angles": ["a"]} for i in range(3)],
            [{"name": "a\u0000b" if i == 0 else f"P{i}", "angles": ["a"]} for i in range(4)],
        ],
        ids=["three_pillars", "nul_name"],
    )
    async def test_fr_d2_9_invalid_output_twice_fails_without_a_row(
        self, pillars: list[dict[str, Any]], env: Env
    ) -> None:
        await seed(env.c, env.brand_id, profile())
        job_id = (await env.post_pillars()).json()["job_id"]
        bad = json.dumps({"pillars": pillars})
        registry, _ = registry_for(env.c.engine, bad, bad)
        await env.run(registry)
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["status"] == "dead"
        assert row["error"]["code"] == "provider_invalid_output"
        assert await n_strategies(env.c.engine) == 0

    async def test_fr_d2_9_provider_error_ends_the_job_after_one_attempt(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        job_id = (await env.post_pillars()).json()["job_id"]
        err = importlib.import_module("app.providers.text.base").ProviderError(
            "http_400", retryable=False
        )
        registry, _ = registry_for(env.c.engine, err)
        await env.run(registry)
        row = await job_row(env.c.engine, uuid.UUID(job_id))
        assert row["status"] in ("failed", "dead")
        assert row["attempts"] == 1
        assert await n_strategies(env.c.engine) == 0

    async def test_fr_a3_viewer_cannot_post_pillars(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        viewer = await env.c.sign_in("viewer")
        r = await env.req("POST", "/pillars", token=viewer)
        assert r.status_code == 403
        assert await pillar_jobs(env.c.engine) == []
