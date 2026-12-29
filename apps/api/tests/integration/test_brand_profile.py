import importlib
import json
import uuid
from collections.abc import AsyncIterator
from functools import partial
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from tests.conftest import Committed
from tests.fixtures.crawl_site import Site, default_site, html
from tests.helpers import as_, client_for, job_row, make_app, make_worker, sql
from tests.integration.test_crawl_job import (
    HOME,
    FakeCtx,
    crawl_job,
    handler,
    make_brand,
    pages_of,
)


def fake_mod() -> Any:
    return importlib.import_module("app.providers.text.fake")


def profile(**changes: Any) -> dict[str, Any]:
    """The canned profile with every evidence cleared, then `changes` (field -> value)."""
    data: dict[str, Any] = json.loads(fake_mod().CANNED["BrandProfile"])
    for f in data.values():
        f["evidence"] = None
    for k, v in changes.items():
        data[k]["value"] = v
    return data


def registry_for(engine: AsyncEngine, *script: str) -> tuple[Any, Any]:
    reg = importlib.import_module("app.providers.registry")
    fake = fake_mod().FakeTextProvider(list(script))
    registry = reg.ProviderRegistry(
        engine, text_providers={"fake": fake}, default=reg.Route("fake", "fake")
    )
    return registry, fake


async def run_crawl(engine: AsyncEngine, registry: Any, site: Site | None = None) -> None:
    client = (site or default_site()).client()
    try:
        worker = make_worker(
            engine,
            handlers={"crawl": partial(handler().run, client=client, registry=registry)},
        )
        assert await worker.run_once() is True
    finally:
        await client.aclose()


async def versions(engine: AsyncEngine, brand_id: uuid.UUID) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        res = await conn.execute(
            text("SELECT * FROM brand_profile_versions WHERE brand_id = :b ORDER BY version"),
            {"b": brand_id},
        )
        return [dict(r._mapping) for r in res]


async def seed(
    c: Committed,
    brand_id: uuid.UUID,
    fields: dict[str, Any],
    edited: list[str] | None = None,
    version: int | None = 1,
) -> None:
    mod = importlib.import_module("app.domain.brands")
    async with AsyncSession(c.engine) as s:
        s.add(
            mod.BrandProfileVersion(
                workspace_id=c.workspace_id,
                brand_id=brand_id,
                version=version,
                fields=fields,
                edited=edited or [],
            )
        )
        await s.commit()


class TestFR_B4:
    async def test_fr_b4_3_crawl_job_synthesises_version_1(self, committed: Committed) -> None:
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        job_id = await crawl_job(committed.engine, committed.workspace_id, brand_id)
        registry, fake = registry_for(committed.engine)
        await run_crawl(committed.engine, registry)
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "succeeded"
        assert row["result"]["profile"] == "version"
        assert [v["version"] for v in await versions(committed.engine, brand_id)] == [1]
        assert [c["output"] for c in fake.calls] == ["BrandProfile"]
        async with committed.engine.connect() as conn:
            n = await conn.scalar(
                text("SELECT count(*) FROM usage_records WHERE job_id = :j"), {"j": job_id}
            )
        assert n == 1

    async def test_fr_b4_4_prompt_is_capped_and_page_text_is_cut(
        self, committed: Committed
    ) -> None:
        site = Site().add("/", html(*[f"/p{i}" for i in range(40)]))
        for i in range(40):
            body = f"<html><head><title>p</title></head><body><p>{'Q' * 20000}</p></body></html>"
            site.add(f"/p{i}", body.encode())
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        await crawl_job(committed.engine, committed.workspace_id, brand_id)
        registry, fake = registry_for(committed.engine)
        await run_crawl(committed.engine, registry, site)
        prompt = fake.calls[0]["prompt"]
        assert len(prompt) <= 60_000
        assert "Q" * 3001 not in prompt
        assert "Q" * 100 in prompt

    async def test_fr_b4_5_foreign_evidence_urls_are_nulled(self, committed: Committed) -> None:
        data = profile()
        data["name"]["evidence"] = {"url": HOME, "snippet": "Nori"}
        data["tagline"]["evidence"] = {"url": "javascript:alert(1)", "snippet": "x"}
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        await crawl_job(committed.engine, committed.workspace_id, brand_id)
        registry, _ = registry_for(committed.engine, json.dumps(data))
        await run_crawl(committed.engine, registry)
        (v,) = await versions(committed.engine, brand_id)
        assert v["fields"]["name"]["evidence"]["url"] == HOME
        assert v["fields"]["tagline"]["evidence"] is None

    async def test_fr_b4_6_two_invalid_outputs_kill_the_job_without_a_version(
        self, committed: Committed
    ) -> None:
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        job_id = await crawl_job(committed.engine, committed.workspace_id, brand_id)
        registry, _ = registry_for(committed.engine, "{}", "{}")
        await run_crawl(committed.engine, registry)
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "dead"
        assert row["error"]["code"] == "provider_invalid_output"
        assert await versions(committed.engine, brand_id) == []
        assert await pages_of(committed.engine, job_id=job_id)

    async def test_fr_b4_7_rerun_of_the_same_job_calls_the_provider_once(
        self, committed: Committed
    ) -> None:
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        job_id = await crawl_job(committed.engine, committed.workspace_id, brand_id)
        registry, fake = registry_for(committed.engine)
        results = []
        for _ in range(2):
            client = default_site().client()
            try:
                results.append(
                    await handler().run(
                        FakeCtx(committed, job_id),
                        {"brand_id": str(brand_id)},
                        client=client,
                        registry=registry,
                    )
                )
            finally:
                await client.aclose()
        assert len(fake.calls) == 1
        assert len(await versions(committed.engine, brand_id)) == 1
        assert results[0] == results[1]
        assert results[0]["profile"] == "version"


class Env:
    def __init__(self, c: Committed, client: AsyncClient, token: str, brand_id: uuid.UUID) -> None:
        self.c, self.client, self.token, self.brand_id = c, client, token, brand_id

    @property
    def base(self) -> str:
        return f"/v1/brands/{self.brand_id}"

    async def req(self, method: str, path: str, **kw: Any) -> httpx.Response:
        return await self.client.request(method, self.base + path, headers=as_(self.token), **kw)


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


class TestFR_B5:
    async def test_fr_b5_8_get_profile(self, env: Env) -> None:
        r = await env.req("GET", "/profile")
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "profile_not_found"
        await seed(env.c, env.brand_id, profile())
        r = await env.req("GET", "/profile")
        assert r.status_code == 200
        body = r.json()
        assert body["version"] == 1
        assert body["edited"] == []
        assert body["fields"]["name"]["value"] == profile()["name"]["value"]
        viewer = await env.c.sign_in("viewer")
        r = await env.client.get(f"{env.base}/profile", headers=as_(viewer))
        assert r.status_code == 200

    async def test_fr_b5_9_patch_makes_version_2(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        old = profile()["tagline"]["value"]
        r = await env.req(
            "PATCH", "/profile", json={"base_version": 1, "fields": {"tagline": "New"}}
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["version"] == 2
        t = body["fields"]["tagline"]
        assert (t["value"], t["confidence"], t["evidence"]) == ("New", 1.0, None)
        assert "tagline" in body["edited"]
        r = await env.req("GET", "/profile", params={"version": 1})
        assert r.json()["fields"]["tagline"]["value"] == old
        r = await env.req("GET", "/profile/versions")
        assert [v["version"] for v in r.json()] == [2, 1]

    async def test_nfr_p1_the_versions_page_by_the_last_one_seen(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        for n in (1, 2, 3):
            body = {"base_version": n, "fields": {"tagline": f"Take {n}"}}
            assert (await env.req("PATCH", "/profile", json=body)).status_code == 200
        seen: list[int] = []
        while True:
            page = {"limit": 3, **({"before": seen[-1]} if seen else {})}
            r = await env.req("GET", "/profile/versions", params=page)
            assert r.status_code == 200, r.text
            if not r.json():
                break
            seen += [v["version"] for v in r.json()]
        assert seen == [4, 3, 2, 1]
        for bad in ({"limit": 0}, {"limit": 101}, {"before": 0}):
            assert (await env.req("GET", "/profile/versions", params=bad)).status_code == 422

    async def test_fr_b5_10_patch_rejections_add_no_row(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        bad: list[tuple[dict[str, Any], int]] = [
            ({"base_version": 7, "fields": {"tagline": "x"}}, 409),
            ({"base_version": 1, "fields": {"colours": ["red"]}}, 422),
            ({"base_version": 1, "fields": {"name": ""}}, 422),
            ({"base_version": 1, "fields": {"nope": "x"}}, 422),
            ({"base_version": 1, "fields": {"description": "x" * 70_000}}, 422),
        ]
        for body, status in bad:
            r = await env.req("PATCH", "/profile", json=body)
            assert r.status_code == status, (list(body["fields"]), r.text)
            if status == 409:
                assert r.json()["error"]["code"] == "profile_version_conflict"
        assert len(await versions(env.c.engine, env.brand_id)) == 1

    async def test_fr_b5_11_recrawl_draft_keeps_user_edits_and_accepts(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile(tagline="Mine"), ["tagline"])
        r = await env.req("POST", "/recrawl")
        assert r.status_code == 202
        job_id = uuid.UUID(r.json()["job_id"])
        other = profile(name="Changed", tagline="Theirs")
        registry, _ = registry_for(env.c.engine, json.dumps(other))
        await run_crawl(env.c.engine, registry)
        assert (await job_row(env.c.engine, job_id))["result"]["profile"] == "draft"
        d = (await env.req("GET", "/profile/draft")).json()
        assert d["version"] is None
        assert d["fields"]["tagline"]["value"] == "Mine"
        assert d["fields"]["name"]["value"] == "Changed"
        r = await env.req("POST", "/profile/draft/accept")
        assert r.status_code == 200
        assert r.json()["version"] == 2
        r = await env.req("GET", "/profile/draft")
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "draft_not_found"

    async def test_fr_b5_12_unchanged_recrawl_and_draft_delete(self, env: Env) -> None:
        await seed(env.c, env.brand_id, profile())
        r = await env.req("POST", "/recrawl")
        job_id = uuid.UUID(r.json()["job_id"])
        registry, _ = registry_for(env.c.engine, json.dumps(profile()))
        await run_crawl(env.c.engine, registry)
        assert (await job_row(env.c.engine, job_id))["result"]["profile"] == "unchanged"
        assert (await env.req("GET", "/profile/draft")).status_code == 404
        await env.req("POST", "/recrawl")
        registry, _ = registry_for(env.c.engine, json.dumps(profile(name="Other")))
        await run_crawl(env.c.engine, registry)
        assert (await env.req("DELETE", "/profile/draft")).status_code == 204
        assert (await env.req("DELETE", "/profile/draft")).status_code == 404

    async def test_fr_b5_13_recrawl_reuses_the_pending_job_and_stops_on_a_draft(
        self, env: Env
    ) -> None:
        r1 = await env.req("POST", "/recrawl")
        assert r1.status_code == 202
        r2 = await env.req("POST", "/recrawl")
        assert r2.status_code == 202
        assert r2.json()["job_id"] == r1.json()["job_id"]
        await sql(
            env.c.engine,
            "UPDATE jobs SET status = 'succeeded' WHERE id = :i",
            i=uuid.UUID(r1.json()["job_id"]),
        )
        await seed(env.c, env.brand_id, profile())
        await seed(env.c, env.brand_id, profile(name="Draft"), version=None)
        r = await env.req("POST", "/recrawl")
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "draft_pending"
