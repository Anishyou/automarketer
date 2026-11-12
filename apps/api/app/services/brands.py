"""Brand creation: a brand from a website URL and the crawl job that reads it (FR-B1), a brand
without a website and the manual_profile job that drafts its profile (FR-B7), and the re-crawl
that refreshes a profile (FR-B5), and the brand's time zone, country and region (FR-H7, FR-D6)
and approval email settings (FR-G6)."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain.brands import Brand
from app.domain.jobs import Job, JobStatus
from app.services import brand_profile
from app.workers.queue import JobQueue


async def create_from_url(db: AsyncSession, workspace_id: uuid.UUID, url: str) -> tuple[Brand, Job]:
    brand = Brand(workspace_id=workspace_id, website_url=url)
    db.add(brand)
    await db.flush()
    job = await _enqueue_crawl(db, workspace_id, brand.id)
    await db.commit()
    return brand, job


async def create_manual(
    db: AsyncSession, workspace_id: uuid.UUID, *, name: str, description: str, vertical: str
) -> tuple[Brand, Job]:
    brand = Brand(workspace_id=workspace_id, website_url=None)
    db.add(brand)
    await db.flush()
    job = await JobQueue.enqueue(
        db,
        workspace_id=workspace_id,
        type="manual_profile",
        payload={
            "brand_id": str(brand.id),
            "name": name,
            "description": description,
            "vertical": vertical,
        },
        # shortcut: one attempt, so a non-retryable provider error ends the job at once, but a
        # 429/5xx gets only the registry's fallback route; a queue terminal-error flag would fix it.
        max_attempts=1,
    )
    await db.commit()
    return brand, job


async def update_settings(
    db: AsyncSession, workspace_id: uuid.UUID, brand_id: uuid.UUID, changes: dict[str, Any]
) -> Brand:
    """Sets the brand's timezone, country, region, digest and quiet hours from `changes`
    (validated by the router). A change to when the digest goes out makes the scheduler compute
    its next send again."""
    brand = await db.scalar(
        select(Brand)
        .where(Brand.id == brand_id, Brand.workspace_id == workspace_id)
        .with_for_update()
    )
    if brand is None:  # deleted after authorize
        raise AppError("brand_not_found", 404, "Brand not found")
    for name, value in changes.items():
        setattr(brand, name, value)
    if changes.keys() & {"digest", "quiet_start", "quiet_end", "timezone"}:
        brand.digest_due_at = None
    await db.commit()
    return brand


async def recrawl(db: AsyncSession, workspace_id: uuid.UUID, brand_id: uuid.UUID) -> Job:
    """The brand's queued or running crawl job, else a new one."""
    # The brand row lock makes two quick clicks share one job.
    url = await db.scalar(
        select(Brand.website_url)
        .where(Brand.id == brand_id, Brand.workspace_id == workspace_id)
        .with_for_update()
    )
    if url is None:
        raise AppError("no_website", 422, "This brand has no website to crawl.")
    if await brand_profile.has_draft(db, workspace_id, brand_id):
        raise AppError(
            "draft_pending", 409, "A draft is already waiting. Accept or discard it first."
        )
    pending = await db.scalar(
        select(Job)
        .where(
            Job.workspace_id == workspace_id,
            Job.type == "crawl",
            Job.status.in_([JobStatus.queued, JobStatus.running]),
            Job.payload["brand_id"].astext == str(brand_id),
        )
        .order_by(Job.created_at.desc())
        .limit(1)
    )
    if pending is not None:
        return pending
    job = await _enqueue_crawl(db, workspace_id, brand_id)
    await db.commit()
    return job


async def _enqueue_crawl(db: AsyncSession, workspace_id: uuid.UUID, brand_id: uuid.UUID) -> Job:
    # One attempt: a failed crawl (typo, blocked, slow) goes straight to the user's "Try again".
    return await JobQueue.enqueue(
        db,
        workspace_id=workspace_id,
        type="crawl",
        payload={"brand_id": str(brand_id)},
        max_attempts=1,
    )
