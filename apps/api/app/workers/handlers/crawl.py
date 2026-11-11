"""The "crawl" job (FR-B1): crawls a brand's website, extracts every page (FR-B3), stores the
raw pages with their extraction (FR-B8) and synthesises the brand profile from them (FR-B4)."""

import time
import uuid
from typing import Any
from urllib.parse import urlsplit

import structlog
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.safe_http import SafeHttpClient
from app.core.settings import get_settings
from app.domain.brands import Brand
from app.providers.registry import ProviderRegistry, build_registry
from app.services import brand_profile
from app.services.brand_intake.crawl import (
    MAX_PAGES,
    crawl,
    homepage_unavailable,
    purge_expired_pages,
    store_pages,
)
from app.services.brand_intake.extract import brand_colours, extract_page
from app.workers.queue import JobContext

log = structlog.get_logger()

EXTRACT_MAX_SECONDS = 20.0  # extraction and colours together, after the crawl's own budget


class CrawlPayload(BaseModel):
    brand_id: uuid.UUID


async def run(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    client: SafeHttpClient | None = None,
    registry: ProviderRegistry | None = None,
) -> dict[str, Any]:
    p = CrawlPayload.model_validate(payload)
    started = time.monotonic()
    async with AsyncSession(ctx.queue.engine) as db:
        purged = await purge_expired_pages(db)  # every workspace, until the NFR-S8 cleanup job
        await db.commit()
        if purged:
            log.info("crawl_pages_purged", count=purged)
        url = await db.scalar(
            select(Brand.website_url).where(
                Brand.id == p.brand_id, Brand.workspace_id == ctx.workspace_id
            )
        )
    if url is None:
        raise AppError("brand_not_found", 404, "Brand not found")
    host = urlsplit(url).hostname or ""

    async def on_page(fetched: int) -> None:
        await ctx.raise_if_cancelled()
        await ctx.set_progress(min(99, round(100 * fetched / MAX_PAGES)))

    user_agent = f"AutoMarketerBot/1.0 (+{get_settings().public_api_url})"
    http = client or SafeHttpClient()
    try:
        result = await crawl(http, url, user_agent=user_agent, on_page=on_page)
        if not result.pages:
            raise homepage_unavailable(host)
        await ctx.raise_if_cancelled()
        deadline = time.monotonic() + EXTRACT_MAX_SECONDS
        # Past the deadline extract_page reads nothing and returns an empty truncated extraction.
        extractions = [
            await extract_page(page.url, page.content_type, page.content, deadline=deadline)
            for page in result.pages
        ]
        await ctx.raise_if_cancelled()
        extractions[0].colours = await brand_colours(
            http, extractions[0], user_agent=user_agent, robots=result.robots, deadline=deadline
        )
    finally:
        if client is None:
            await http.aclose()
    async with AsyncSession(ctx.queue.engine) as db:
        await store_pages(
            db,
            workspace_id=ctx.workspace_id,
            brand_id=p.brand_id,
            job_id=ctx.job_id,
            pages=result.pages,
            extractions=extractions,
        )
    await ctx.raise_if_cancelled()
    profile = await brand_profile.synthesise(
        ctx.queue.engine,
        registry or build_registry(get_settings(), ctx.queue.engine),
        workspace_id=ctx.workspace_id,
        brand_id=p.brand_id,
        job_id=ctx.job_id,
        pages=[(page.url, e) for page, e in zip(result.pages, extractions, strict=True)],
    )
    log.info(
        "crawl_finished",
        job_id=str(ctx.job_id),
        brand_id=str(p.brand_id),
        host=host,
        pages=len(result.pages),
        fetched=result.fetched,
        stopped=result.stopped,
        extractions_truncated=sum(e.truncated for e in extractions),
        colours=len(extractions[0].colours),
        duration_ms=round((time.monotonic() - started) * 1000),
    )
    return {
        "pages": len(result.pages),
        "fetched": result.fetched,
        "skipped": dict(result.skipped),
        "stopped": result.stopped,
        "profile": profile,
    }
