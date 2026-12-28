"""Brand creation: a brand from a website URL and the crawl job that reads it (FR-B1), a brand
without a website and the manual_profile job that drafts its profile (FR-B7), and the re-crawl
that refreshes a profile (FR-B5), and the brand's time zone, country and region (FR-H7, FR-D6)
and approval email settings (FR-G6), and the workspace's brand list with each card's summary
(FR-M1)."""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import AppError
from app.domain.accounts import Workspace
from app.domain.assets import Asset
from app.domain.brands import Brand, BrandProfileVersion
from app.domain.calendar import CalendarSlot
from app.domain.jobs import Job, JobStatus
from app.domain.posts import Post
from app.domain.social_accounts import SOCIAL_PLATFORMS, SocialAccount
from app.providers.storage.base import Storage
from app.providers.storage.keys import asset_key
from app.services import brand_profile, photo_requests
from app.services.assets import URL_EXPIRES_IN
from app.workers.queue import JobQueue

COVERS = 5


def now() -> datetime:
    """The current time; tests replace it."""
    return datetime.now(UTC)


@dataclass
class NextPost:
    starts_at: datetime
    platform: str


@dataclass
class BrandSummary:
    """One brand card: the profile fields are None until a numbered profile version exists."""

    id: uuid.UUID
    website_url: str | None
    timezone: str
    name: str | None = None
    vertical: str | None = None
    colour: str | None = None
    next_post: NextPost | None = None
    needs_review: int = 0
    accounts: list[str] = field(default_factory=list)
    covers: list[str] = field(default_factory=list)


async def _new_brand(db: AsyncSession, workspace_id: uuid.UUID, url: str | None) -> Brand:
    """The brand, added and flushed, in the workspace's default time zone (FR-L4)."""
    zone = await db.scalar(select(Workspace.timezone).where(Workspace.id == workspace_id))
    brand = Brand(
        workspace_id=workspace_id,
        website_url=url,
        timezone=zone or "UTC",
        drafts_held_until=_first_hold(),
    )
    db.add(brand)
    await db.flush()
    return brand


def _first_hold() -> datetime:
    """A new brand's drafts wait for its owner photos as long as an unanswered request would."""
    return datetime.now(UTC) + photo_requests.LIFETIME


async def create_from_url(db: AsyncSession, workspace_id: uuid.UUID, url: str) -> tuple[Brand, Job]:
    brand = await _new_brand(db, workspace_id, url)
    job = await _enqueue_crawl(db, workspace_id, brand.id)
    await db.commit()
    return brand, job


async def create_manual(
    db: AsyncSession, workspace_id: uuid.UUID, *, name: str, description: str, vertical: str
) -> tuple[Brand, Job]:
    brand = await _new_brand(db, workspace_id, None)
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


async def get(db: AsyncSession, workspace_id: uuid.UUID, brand_id: uuid.UUID) -> Brand:
    brand = await db.scalar(
        select(Brand).where(Brand.id == brand_id, Brand.workspace_id == workspace_id)
    )
    if brand is None:  # deleted after authorize
        raise AppError("brand_not_found", 404, "Brand not found")
    return brand


async def update_settings(
    db: AsyncSession, workspace_id: uuid.UUID, brand_id: uuid.UUID, changes: dict[str, Any]
) -> Brand:
    """Sets the brand's timezone, country, region, digest, quiet hours and brand bar from
    `changes` (validated by the router). A change to when the digest goes out makes the scheduler
    compute its next send again."""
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


async def list_for_workspace(
    db: AsyncSession,
    storage: Storage,
    workspace_id: uuid.UUID,
    cursor: uuid.UUID | None,
    limit: int,
) -> tuple[list[BrandSummary], uuid.UUID | None]:
    """The workspace's brands in creation order; the cursor is the last item's id. Six statements
    per page whatever its size: the card data is read for every brand on the page at once."""
    query = select(Brand).where(Brand.workspace_id == workspace_id)
    if cursor is not None:
        query = query.where(Brand.id > cursor)
    found = list(await db.scalars(query.order_by(Brand.id).limit(limit + 1)))
    page = found[:limit]
    next_cursor = page[-1].id if len(found) > limit else None
    if not page:
        return [], next_cursor
    ids = [b.id for b in page]
    by_id = {b.id: BrandSummary(b.id, b.website_url, b.timezone) for b in page}

    fields = BrandProfileVersion.fields
    profiles = await db.execute(
        select(
            BrandProfileVersion.brand_id,
            fields["name"]["value"].astext,
            fields["industry"]["value"]["vertical"].astext,
            fields["colours"]["value"][0].astext,
        )
        .where(
            BrandProfileVersion.workspace_id == workspace_id,
            BrandProfileVersion.brand_id.in_(ids),
            BrandProfileVersion.version.is_not(None),
        )
        .ext(distinct_on(BrandProfileVersion.brand_id))
        .order_by(BrandProfileVersion.brand_id, BrandProfileVersion.version.desc())
    )
    for brand_id, name, vertical, colour in profiles:
        summary = by_id[brand_id]
        summary.name, summary.vertical, summary.colour = name, vertical, colour

    # A skipped post won't go out, so its slot is not the next post.
    slots = await db.execute(
        select(CalendarSlot.brand_id, CalendarSlot.starts_at, CalendarSlot.platform)
        .outerjoin(Post, and_(Post.slot_id == CalendarSlot.id, Post.workspace_id == workspace_id))
        .where(
            CalendarSlot.workspace_id == workspace_id,
            CalendarSlot.brand_id.in_(ids),
            CalendarSlot.starts_at >= now(),
            Post.status.is_distinct_from("skipped"),
        )
        .ext(distinct_on(CalendarSlot.brand_id))
        .order_by(CalendarSlot.brand_id, CalendarSlot.starts_at, CalendarSlot.id)
    )
    for brand_id, starts_at, platform in slots:
        by_id[brand_id].next_post = NextPost(starts_at, platform)

    waiting = await db.execute(
        select(Post.brand_id, func.count())
        .where(
            Post.workspace_id == workspace_id,
            Post.brand_id.in_(ids),
            Post.status == "needs_review",
        )
        .group_by(Post.brand_id)
    )
    for brand_id, n in waiting:
        by_id[brand_id].needs_review = n

    connected = {
        (brand_id, platform)
        for brand_id, platform in await db.execute(
            select(SocialAccount.brand_id, SocialAccount.platform).where(
                SocialAccount.workspace_id == workspace_id,
                SocialAccount.brand_id.in_(ids),
                SocialAccount.disconnected_at.is_(None),
            )
        )
    }
    for summary in by_id.values():
        summary.accounts = [p for p in SOCIAL_PLATFORMS if (summary.id, p) in connected]

    # The brand's own photos, newest first, each as its live thumbnail when it has one.
    rank = func.row_number().over(
        partition_by=Asset.brand_id, order_by=(Asset.created_at.desc(), Asset.id.desc())
    )
    originals = (
        select(Asset.id, Asset.brand_id, Asset.ext, rank.label("rank"))
        .where(
            Asset.workspace_id == workspace_id,
            Asset.brand_id.in_(ids),
            Asset.parent_id.is_(None),
            Asset.deleted_at.is_(None),
            Asset.type == "image",
            Asset.source != "generated",
        )
        .subquery()
    )
    thumb = aliased(Asset)
    covers = await db.execute(
        select(
            originals.c.brand_id,
            func.coalesce(thumb.id, originals.c.id),
            func.coalesce(thumb.ext, originals.c.ext),
        )
        .outerjoin(
            thumb,
            and_(
                thumb.parent_id == originals.c.id,
                thumb.workspace_id == workspace_id,
                thumb.variant == "thumbnail",
                thumb.deleted_at.is_(None),
            ),
        )
        .where(originals.c.rank <= COVERS)
        .order_by(originals.c.brand_id, originals.c.rank)
    )
    for brand_id, asset_id, ext in covers:
        key = asset_key(workspace_id, brand_id, asset_id, ext)
        by_id[brand_id].covers.append(await storage.signed_url(key, URL_EXPIRES_IN))
    return list(by_id.values()), next_cursor
