"""Autopilot's silent approval (FR-G4). In a brand whose saved strategy has `autopilot`, a post
without any flag is announced by email and approved WINDOW later, unless someone decided or
changed it first (every ReviewEvent clears `posts.auto_approve_at`). `run` is the tick's step,
`send` the `autopilot_notice` job. A post with a flag, one someone took back (undo) and one that
goes out before its window ends wait for a person."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from pydantic import BaseModel
from sqlalchemy import ColumnElement, String, exists, func, or_, select, update
from sqlalchemy import cast as sql_cast
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import contains_eager

from app.core.errors import AppError
from app.core.permissions import MATRIX, Permission
from app.core.settings import get_settings
from app.domain.accounts import Membership, User, not_deleting
from app.domain.assets import Asset
from app.domain.brands import Brand
from app.domain.calendar import CalendarSlot
from app.domain.client_links import PostComment
from app.domain.jobs import Job, JobStatus
from app.domain.posts import Post, PostVariant
from app.domain.reviews import ReviewEvent
from app.domain.strategy import Strategy
from app.providers.email.base import Email, EmailError, EmailProvider
from app.services import brand_profile, review
from app.services.approval.digest import PLATFORM_NAMES, SKIPPED, TEMPLATES, _quiet, _when
from app.services.approval.links import brand_name
from app.services.approval.notices import MAX_ATTEMPTS, release_at
from app.services.strategy.calendar import zone
from app.workers.queue import JobContext, JobQueue

log = structlog.get_logger()

WINDOW = timedelta(hours=24)
RETRY_ROOM = timedelta(minutes=30)  # more than the job's retries take: all get the whole window
SETTLE = timedelta(minutes=15)  # so posts written together are in one email
LIMIT = 100  # brands announced and posts approved per tick
POSTS_MAX = 25  # in one email; the rest get the next one
PENDING = (JobStatus.queued, JobStatus.running)


def now() -> datetime:
    """The current time; tests replace it."""
    return datetime.now(UTC)


def _on() -> ColumnElement[bool]:
    """Post's brand is on autopilot, in a workspace that isn't being deleted."""
    on = exists().where(
        Strategy.brand_id == Post.brand_id, Strategy.autopilot, Strategy.saved_at.is_not(None)
    )
    return on & not_deleting(Post.workspace_id)


def _flagless() -> ColumnElement[bool]:
    flagged = PostVariant.review_flags != []
    return ~exists().where(PostVariant.post_id == Post.id, flagged)


def _uncommented() -> ColumnElement[bool]:
    """FR-G5: what a client wrote about a post is read by a person."""
    return ~exists().where(PostComment.post_id == Post.id)


def _photo_gone() -> ColumnElement[bool]:
    return exists().where(
        PostVariant.post_id == Post.id,
        Asset.id == PostVariant.asset_id,
        Asset.deleted_at.is_not(None),
    )


def _to_announce(at: datetime) -> list[ColumnElement[bool]]:
    """The posts autopilot may take, for a query on Post joined with CalendarSlot."""
    latest = (
        select(ReviewEvent.kind)
        .where(ReviewEvent.post_id == Post.id)
        .order_by(ReviewEvent.id.desc())
        .limit(1)
        .correlate(Post)
        .scalar_subquery()
    )
    return [
        Post.status == "needs_review",
        Post.auto_approve_at.is_(None),
        Post.pending_job_id.is_(None),
        CalendarSlot.starts_at > at + WINDOW + RETRY_ROOM,
        ~_photo_gone(),
        func.coalesce(latest, "") != "undo",
        _flagless(),
        _uncommented(),
        _on(),
    ]


async def run(engine: AsyncEngine) -> int:
    """The tick's step: a notice job for each brand with posts to announce, and an approval for
    each announced post whose window has passed. Returns the posts approved."""
    at = now()
    async with AsyncSession(engine) as s, s.begin():
        await _announce(s, at)
    async with AsyncSession(engine, expire_on_commit=False) as s, s.begin():
        return await _approve_due(s, at)


async def _announce(s: AsyncSession, at: datetime) -> None:
    waits = exists().where(
        Job.workspace_id == Brand.workspace_id,
        Job.type == "autopilot_notice",
        Job.status.in_(PENDING),
        Job.payload["brand_id"].astext == sql_cast(Brand.id, String),
    )
    # At most one job per brand and hour, also when every email fails.
    key = f"{at:%Y-%m-%dT%H}"
    tried = exists().where(
        Job.workspace_id == Brand.workspace_id,
        Job.dedupe_key == func.concat("autopilot_notice:", Brand.id, f":{key}"),
    )
    ready = exists().where(
        Post.brand_id == Brand.id, CalendarSlot.id == Post.slot_id, *_to_announce(at)
    )
    brands = await s.scalars(
        select(Brand)
        .where(ready, ~or_(waits, tried))
        .order_by(Brand.id)
        .limit(LIMIT)
        .with_for_update(skip_locked=True)
    )
    for brand in brands:
        await JobQueue.enqueue(
            s,
            workspace_id=brand.workspace_id,
            type="autopilot_notice",
            payload={"brand_id": str(brand.id)},
            run_after=release_at(at + SETTLE, brand.timezone, _quiet(brand)),
            dedupe_key=f"autopilot_notice:{brand.id}:{key}",
            max_attempts=MAX_ATTEMPTS,
        )


async def _approve_due(s: AsyncSession, at: datetime) -> int:
    due = await s.scalars(
        select(Post)
        .where(Post.status == "needs_review", Post.auto_approve_at <= at)
        .order_by(Post.id)  # the order every writer locks posts in
        .limit(LIMIT)
        .with_for_update(of=Post, skip_locked=True)
    )
    approved = 0
    for post in list(due):
        # What changed since the email without a ReviewEvent: a flag, the photo or the setting.
        still = await s.scalar(
            select(Post.id).where(Post.id == post.id, _flagless(), _uncommented(), _on())
        )
        try:
            if still is None or post.slot.starts_at <= at:
                raise AppError("autopilot_held", 409, "This post waits for a person.")
            await review._approve(s, post, None, post.version, channel="auto")
        except AppError as exc:
            post.auto_approve_at = None
            log.info("autopilot_held", post_id=str(post.id), code=exc.code)
        else:
            approved += 1
            log.info("post_approved", post_id=str(post.id), version=post.version, channel="auto")
    return approved


class Announcement(BaseModel):
    """What a notice job's emails promise, kept in its payload so a retry sends the same one to
    the approvers who don't have it yet."""

    until: datetime
    posts: dict[uuid.UUID, int]  # id: version
    told: list[uuid.UUID] = []  # users


async def send(
    engine: AsyncEngine,
    email: EmailProvider,
    *,
    ctx: JobContext,
    brand_id: uuid.UUID,
    earlier: Announcement | None = None,
) -> dict[str, Any]:
    """The `autopilot_notice` job: tells every approver of the brand which posts will be approved
    and when, and only then sets that time. A failed email is tried again on the job's next
    attempt; after the last one, the posts wait for a person unless someone was told."""
    at = now()
    if earlier is not None and earlier.until < at + WINDOW:
        earlier = None  # too late to give everyone the whole window: announced afresh
    until = (
        earlier.until
        if earlier
        else (at + WINDOW + RETRY_ROOM).replace(second=0, microsecond=0) + timedelta(minutes=1)
    )
    async with AsyncSession(engine, expire_on_commit=False) as db:
        brand = await db.get(Brand, brand_id)
        if brand is None or brand.workspace_id != ctx.workspace_id:
            return SKIPPED
        query = (
            select(Post)
            .join(Post.slot)
            .options(contains_eager(Post.slot))
            .where(Post.brand_id == brand_id, *_to_announce(at), CalendarSlot.starts_at > until)
            .order_by(CalendarSlot.starts_at, Post.id)
            .limit(POSTS_MAX)
        )
        if earlier:
            query = query.where(Post.id.in_(earlier.posts))
        posts = [
            p
            for p in (await db.scalars(query)).all()
            if not await review._blocks(db, p)
            and (earlier is None or earlier.posts[p.id] == p.version)
        ]
        if not posts:
            return SKIPPED
        name = brand_name(await brand_profile._current(db, ctx.workspace_id, brand_id))
        recipients = await _recipients(db, ctx.workspace_id)
        attempts = await db.scalar(select(Job.max_attempts).where(Job.id == ctx.job_id))
    tz = zone(brand.timezone)
    cards = [
        {"goes_out": _when(p.slot.starts_at.astimezone(tz)), "copies": _copies(p)} for p in posts
    ]
    plan = earlier or Announcement(until=until, posts={p.id: p.version for p in posts})
    sent = failed = 0
    for user_id, address in recipients:
        if user_id in plan.told:
            continue
        await ctx.raise_if_cancelled()
        try:
            await email.send(render(cards, name, _when(until.astimezone(tz)), address))
        except EmailError:
            failed += 1
            log.warning("autopilot_notice_failed", brand_id=str(brand_id))
            continue
        sent += 1
        plan.told.append(user_id)
        async with engine.begin() as conn:
            payload = {"brand_id": str(brand_id), "earlier": plan.model_dump(mode="json")}
            await conn.execute(update(Job).where(Job.id == ctx.job_id).values(payload=payload))
    if not plan.told or (failed and ctx.attempt < (attempts or 0)):
        raise EmailError("an autopilot notice could not be sent")
    async with AsyncSession(engine) as db, db.begin():
        for p in sorted(posts, key=lambda p: p.id):
            await db.execute(
                update(Post)
                .where(Post.id == p.id, Post.version == p.version, Post.status == "needs_review")
                .where(_on(), _uncommented())
                .values(auto_approve_at=until)
            )
    log.info("autopilot_announced", brand_id=str(brand_id), posts=len(posts), untold=failed)
    return {"outcome": "sent", "posts": len(posts), "emails": len(plan.told)}


def _copies(post: Post) -> list[dict[str, str]]:
    """Each different text of the post, with the platforms that show it."""
    where: dict[str, list[str]] = {}
    for v in post.variants:
        where.setdefault(v.text, []).append(PLATFORM_NAMES[v.platform])
    return [{"where": ", ".join(names), "text": text} for text, names in where.items()]


async def _recipients(db: AsyncSession, workspace_id: uuid.UUID) -> list[tuple[uuid.UUID, str]]:
    """The members who may approve and want approval emails, else the owner: someone is told."""
    members = (
        await db.execute(
            select(User.id, User.email, Membership.role, Membership.approval_emails)
            .join(Membership, Membership.user_id == User.id)
            .where(
                Membership.workspace_id == workspace_id,
                Membership.role.in_([r.value for r in MATRIX[Permission.edit]]),
            )
            .order_by(User.email)
        )
    ).all()
    wanted = [(m.id, m.email) for m in members if m.approval_emails]
    return wanted or [(m.id, m.email) for m in members if m.role in MATRIX[Permission.own]]


def render(cards: list[dict[str, Any]], brand: str, until: str, to: str) -> Email:
    """The email: an HTML part and a plain-text part with the same copy and link."""
    one = len(cards) == 1
    these, it = ("this post", "it") if one else ("these posts", "a post")
    web = get_settings().public_web_url
    values = {
        "subject": (
            "1 post will be approved tomorrow"
            if one
            else f"{len(cards)} posts will be approved tomorrow"
        ),
        "line": f"Autopilot is on for {brand}. We'll approve {these} on {until}, unless you "
        f"change or reject {it} first.",
        "cards": cards,
        "action": "See it in Review" if one else "See them in Review",
        "brand": brand,
        "url": f"{web}/review",
        "settings_url": f"{web}/settings/notifications",
        "to": to,
    }
    return Email(
        to=to,
        subject=str(values["subject"]),
        text=TEMPLATES.get_template("autopilot_notice.txt").render(values),
        html=TEMPLATES.get_template("autopilot_notice.html").render(values),
    )
