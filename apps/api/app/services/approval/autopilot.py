"""Autopilot's silent approval (FR-G4). In a brand whose saved strategy has `autopilot`, a post
without any flag is announced by email and approved WINDOW later, unless someone decided or
changed it first (every ReviewEvent clears `posts.auto_approve_at`). `run` is the tick's step,
`send` the `autopilot_notice` job. A post with a flag, one someone took back (undo) and one that
goes out before its window ends wait for a person."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import ColumnElement, String, exists, func, or_, select, update
from sqlalchemy import cast as sql_cast
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import contains_eager

from app.core.errors import AppError
from app.core.permissions import MATRIX, Permission
from app.core.settings import get_settings
from app.domain.accounts import Membership, User, not_deleting
from app.domain.brands import Brand
from app.domain.calendar import CalendarSlot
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
        CalendarSlot.starts_at > at + WINDOW,
        func.coalesce(latest, "") != "undo",
        _flagless(),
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
        still = await s.scalar(select(Post.id).where(Post.id == post.id, _flagless(), _on()))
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


async def send(
    engine: AsyncEngine, email: EmailProvider, *, ctx: JobContext, brand_id: uuid.UUID
) -> dict[str, Any]:
    """The `autopilot_notice` job: tells the brand's approvers which posts will be approved and
    when, and only then sets that time. A retry can send the email again, never skip it."""
    at = now()
    until = (at + WINDOW).replace(second=0, microsecond=0) + timedelta(minutes=1)
    async with AsyncSession(engine, expire_on_commit=False) as db:
        brand = await db.get(Brand, brand_id)
        if brand is None or brand.workspace_id != ctx.workspace_id:
            return SKIPPED
        found = await db.scalars(
            select(Post)
            .join(Post.slot)
            .options(contains_eager(Post.slot))
            .where(Post.brand_id == brand_id, *_to_announce(at), CalendarSlot.starts_at > until)
            .order_by(CalendarSlot.starts_at, Post.id)
            .limit(POSTS_MAX)
        )
        posts = [p for p in found.all() if not await review._blocks(db, p)]
        if not posts:
            return SKIPPED
        name = brand_name(await brand_profile._current(db, ctx.workspace_id, brand_id))
        recipients = await _recipients(db, ctx.workspace_id)
    tz = zone(brand.timezone)
    cards = [
        {
            "goes_out": _when(p.slot.starts_at.astimezone(tz)),
            "where": ", ".join(PLATFORM_NAMES[v.platform] for v in p.variants),
            "text": p.variants[0].text,
        }
        for p in posts
    ]
    sent = 0
    for address in recipients:
        await ctx.raise_if_cancelled()
        try:
            await email.send(render(cards, name, _when(until.astimezone(tz)), address))
            sent += 1
        except EmailError:
            log.warning("autopilot_notice_failed", brand_id=str(brand_id))
    if not sent:
        raise EmailError("no autopilot notice could be sent")
    async with AsyncSession(engine) as db, db.begin():
        for p in sorted(posts, key=lambda p: p.id):
            await db.execute(
                update(Post)
                .where(Post.id == p.id, Post.version == p.version, Post.status == "needs_review")
                .where(_on())
                .values(auto_approve_at=until)
            )
    log.info("autopilot_announced", brand_id=str(brand_id), posts=len(posts), emails=sent)
    return {"outcome": "sent", "posts": len(posts), "emails": sent}


async def _recipients(db: AsyncSession, workspace_id: uuid.UUID) -> list[str]:
    """The members who may approve and want approval emails, else the owner: someone is told."""
    members = (
        await db.execute(
            select(User.email, Membership.role, Membership.approval_emails)
            .join(Membership, Membership.user_id == User.id)
            .where(
                Membership.workspace_id == workspace_id,
                Membership.role.in_([r.value for r in MATRIX[Permission.edit]]),
            )
            .order_by(User.email)
        )
    ).all()
    wanted = [m.email for m in members if m.approval_emails]
    return wanted or [m.email for m in members if m.role in MATRIX[Permission.own]]


def render(cards: list[dict[str, str]], brand: str, until: str, to: str) -> Email:
    """The email: an HTML part and a plain-text part with the same copy and link."""
    one = len(cards) == 1
    these, any_ = ("this post", "it") if one else ("these posts", "one")
    web = get_settings().public_web_url
    values = {
        "subject": (
            "1 post will be approved tomorrow"
            if one
            else f"{len(cards)} posts will be approved tomorrow"
        ),
        "line": f"Autopilot is on for {brand}. We'll approve {these} on {until}, unless you "
        f"change, reject or skip {any_} first.",
        "cards": cards,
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
