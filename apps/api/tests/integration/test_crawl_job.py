import importlib
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from functools import partial
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from tests.conftest import Committed
from tests.fixtures.crawl_site import Site, default_site, html
from tests.helpers import accounts, add_job, job_row, make_worker, sql, wait_for_status

UA = "AutoMarketerBot/1.0 (+http://localhost:5110)"
HOME = "https://example.com/"


def handler() -> Any:
    return importlib.import_module("app.workers.handlers.crawl")


def crawl_mod() -> Any:
    return importlib.import_module("app.services.brand_intake.crawl")


async def make_brand(engine: AsyncEngine, workspace_id: uuid.UUID, url: str | None) -> uuid.UUID:
    brands = importlib.import_module("app.domain.brands")
    async with AsyncSession(engine, expire_on_commit=False) as s:
        brand = brands.Brand(workspace_id=workspace_id, website_url=url)
        s.add(brand)
        await s.commit()
        brand_id: uuid.UUID = brand.id
        return brand_id


async def crawl_job(engine: AsyncEngine, workspace_id: uuid.UUID, brand_id: uuid.UUID) -> uuid.UUID:
    return await add_job(engine, workspace_id, "crawl", {"brand_id": str(brand_id)}, max_attempts=1)


async def pages_of(engine: AsyncEngine, **where: Any) -> list[Any]:
    clause = " AND ".join(f"{k} = :{k}" for k in where) or "true"
    async with engine.connect() as conn:
        result = await conn.execute(
            text(f"SELECT * FROM crawl_pages WHERE {clause} ORDER BY position"),  # noqa: S608
            where,
        )
        return list(result)


async def run_worker(engine: AsyncEngine, site: Site, **client_kwargs: Any) -> None:
    client = site.client(**client_kwargs)
    try:
        worker = make_worker(engine, handlers={"crawl": partial(handler().run, client=client)})
        assert await worker.run_once() is True
    finally:
        await client.aclose()


@asynccontextmanager
async def other_workspace(committed: Committed) -> AsyncIterator[uuid.UUID]:
    async with AsyncSession(committed.engine, expire_on_commit=False) as s:
        ws = accounts().Workspace(name="Other Kitchen")
        s.add(ws)
        await s.commit()
    try:
        yield ws.id
    finally:
        await sql(committed.engine, "DELETE FROM workspaces WHERE id = :i", i=ws.id)


class FakeCtx:
    def __init__(self, committed: Committed, job_id: uuid.UUID) -> None:
        self.job_id = job_id
        self.workspace_id = committed.workspace_id
        self.attempt = 1
        self.queue = SimpleNamespace(engine=committed.engine)
        self.progress: list[int] = []

    async def set_progress(self, pct: int) -> None:
        self.progress.append(pct)

    async def raise_if_cancelled(self) -> None:
        return None


async def add_page(
    engine: AsyncEngine,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    job_id: uuid.UUID,
    age_days: int,
) -> None:
    brands = importlib.import_module("app.domain.brands")
    async with AsyncSession(engine, expire_on_commit=False) as s:
        s.add(
            brands.CrawlPage(
                workspace_id=workspace_id,
                brand_id=brand_id,
                job_id=job_id,
                position=0,
                url=HOME,
                status_code=200,
                content_type="text/html",
                content=b"<html></html>",
                created_at=datetime.now(UTC) - timedelta(days=age_days),
            )
        )
        await s.commit()


class TestFR_B1:
    @pytest.mark.parametrize("kind", ["dns_error", "timeout", "homepage_unavailable"])
    async def test_fr_b1_11_homepage_failure_kills_the_job_with_its_code(
        self, kind: str, committed: Committed
    ) -> None:
        site = Site()
        kwargs: dict[str, Any] = {}
        if kind == "dns_error":
            site.unresolvable.add("example.com")
        elif kind == "timeout":
            site.add("/", html(), delay=0.5)
            kwargs["timeout"] = 0.2
        else:
            site.add("/", html(), status=500)
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        job_id = await crawl_job(committed.engine, committed.workspace_id, brand_id)
        await run_worker(committed.engine, site, **kwargs)
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "dead"
        assert row["attempts"] == 1
        assert row["error"]["code"] == kind
        assert await pages_of(committed.engine, job_id=job_id) == []

    async def test_fr_b1_14_job_stores_the_pages_and_reports_a_result(
        self, committed: Committed
    ) -> None:
        site = default_site()
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        job_id = await crawl_job(committed.engine, committed.workspace_id, brand_id)
        await run_worker(committed.engine, site)
        row = await job_row(committed.engine, job_id)
        assert row["status"] == "succeeded"
        assert row["progress"] == 100
        assert {"pages", "fetched", "skipped", "stopped"} <= set(row["result"])
        rows = await pages_of(committed.engine, job_id=job_id)
        assert len(rows) == row["result"]["pages"] >= 2
        for i, r in enumerate(rows):
            assert r.workspace_id == committed.workspace_id
            assert r.brand_id == brand_id
            assert r.position == i
            assert r.status_code == 200
            assert r.content_type.startswith("text/html")
            path = r.url.removeprefix("https://example.com")
            assert bytes(r.content) == site.pages[("example.com", path)].body
        assert {req.headers["user-agent"] for req in site.requests} == {UA}

    async def test_fr_b1_15_progress_never_decreases_and_a_rerun_leaves_one_set(
        self, committed: Committed
    ) -> None:
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        job_id = await crawl_job(committed.engine, committed.workspace_id, brand_id)
        results = []
        ctxs = []
        for _ in range(2):
            client = default_site().client()
            ctx = FakeCtx(committed, job_id)
            try:
                results.append(await handler().run(ctx, {"brand_id": str(brand_id)}, client=client))
            finally:
                await client.aclose()
            ctxs.append(ctx)
        for ctx in ctxs:
            assert ctx.progress
            assert ctx.progress == sorted(ctx.progress)
            assert max(ctx.progress) <= 99
        rows = await pages_of(committed.engine, job_id=job_id)
        assert len(rows) == results[0]["pages"] == results[1]["pages"]

    async def test_fr_b1_16_cancel_before_the_second_fetch_ends_cancelled_without_rows(
        self, committed: Committed
    ) -> None:
        site = default_site()
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        job_id = await crawl_job(committed.engine, committed.workspace_id, brand_id)

        async def cancel_on_homepage(req: Any) -> None:
            if req.path == "/":
                await sql(
                    committed.engine,
                    "UPDATE jobs SET cancel_requested = true WHERE id = :i",
                    i=job_id,
                )

        site.on_request = cancel_on_homepage
        await run_worker(committed.engine, site)
        row = await wait_for_status(committed.engine, job_id, "cancelled")
        assert row["status"] == "cancelled"
        assert await pages_of(committed.engine, job_id=job_id) == []

    async def test_fr_b1_17_brand_in_another_workspace_is_not_found_and_not_fetched(
        self, committed: Committed
    ) -> None:
        site = default_site()
        async with other_workspace(committed) as other_id:
            brand_id = await make_brand(committed.engine, other_id, HOME)
            job_id = await crawl_job(committed.engine, committed.workspace_id, brand_id)
            await run_worker(committed.engine, site)
            row = await job_row(committed.engine, job_id)
            assert row["status"] == "dead"
            assert row["error"]["code"] == "brand_not_found"
            assert site.requests == []
            assert await pages_of(committed.engine) == []


class TestFR_B8:
    async def test_fr_b8_18_purge_deletes_only_rows_older_than_30_days(
        self, committed: Committed
    ) -> None:
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        old_job = await crawl_job(committed.engine, committed.workspace_id, brand_id)
        new_job = await crawl_job(committed.engine, committed.workspace_id, brand_id)
        await add_page(committed.engine, committed.workspace_id, brand_id, old_job, 31)
        await add_page(committed.engine, committed.workspace_id, brand_id, new_job, 29)
        async with AsyncSession(committed.engine) as s:
            deleted = await crawl_mod().purge_expired_pages(s)
            await s.commit()
        assert deleted == 1
        assert await pages_of(committed.engine, job_id=old_job) == []
        assert len(await pages_of(committed.engine, job_id=new_job)) == 1

    async def test_fr_b8_18_a_crawl_job_purges_expired_rows_of_other_workspaces(
        self, committed: Committed
    ) -> None:
        async with other_workspace(committed) as other_id:
            other_brand = await make_brand(committed.engine, other_id, HOME)
            other_job = await crawl_job(committed.engine, other_id, other_brand)
            await add_page(committed.engine, other_id, other_brand, other_job, 31)
            # Finished, so the worker claims this test's job and not the older one.
            await sql(
                committed.engine, "UPDATE jobs SET status = 'succeeded' WHERE id = :i", i=other_job
            )
            brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
            job_id = await crawl_job(committed.engine, committed.workspace_id, brand_id)
            await run_worker(committed.engine, default_site())
            assert (await job_row(committed.engine, job_id))["status"] == "succeeded"
            assert await pages_of(committed.engine, job_id=other_job) == []
