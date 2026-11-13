"""Publish notices (FR-H4): when a publish round ends `failed` or `exported`, one
`publish_notice` job per member who may approve, enqueued inside the terminal write's
transaction. A `failed` notice is held past the brand's quiet hours; `exported` never is. The
email itself is `notice_email`, run by the job. Imported by `publishing`, so this module imports
neither it nor `digest` or `links`."""

import uuid
from datetime import UTC, datetime, time, timedelta

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import MATRIX, Permission
from app.domain.accounts import Membership
from app.domain.brands import Brand
from app.domain.posts import Post
from app.services.strategy.calendar import to_utc, zone
from app.workers.queue import JobQueue

log = structlog.get_logger()

KINDS = ("failed", "exported")
MAX_ATTEMPTS = 8  # backoff 10 s doubling: the last retry about 21 minutes after the first


def now() -> datetime:
    """The current time; tests replace it."""
    return datetime.now(UTC)


def release_at(at: datetime, tz_name: str, quiet: tuple[time, time] | None) -> datetime:
    """`at`, or the end of the brand-local quiet window [start, end) it falls in."""
    if quiet is None:
        return at
    start, end = quiet
    tz = zone(tz_name)
    local = at.astimezone(tz)
    t, day = local.time(), local.date()
    if start < end:
        if not start <= t < end:
            return at
    elif t >= start:
        day += timedelta(days=1)  # the before-midnight part ends tomorrow
    elif t >= end:
        return at
    release = to_utc(day, end.isoformat(), tz)
    if release <= at:  # an ambiguous end resolved to its first occurrence: take the second
        release = datetime.combine(day, end.replace(fold=1), tzinfo=tz).astimezone(UTC)
    return release


async def enqueue(s: AsyncSession, post_id: uuid.UUID, kind: str) -> int:
    """One notice job per owner, admin and editor (dedupe: once per post per round); returns
    how many. Never raises and never commits: a failure rolls back only its own savepoint, so
    the caller's terminal write still commits."""
    try:
        async with s.begin_nested():
            workspace_id, round_, tz_name, quiet_start, quiet_end = (
                await s.execute(
                    select(
                        Post.workspace_id,
                        Post.publish_round,
                        Brand.timezone,
                        Brand.quiet_start,
                        Brand.quiet_end,
                    )
                    .join(Brand, Brand.id == Post.brand_id)
                    .where(Post.id == post_id)
                )
            ).one()
            roles = [r.value for r in MATRIX[Permission.edit]]
            users = list(
                await s.scalars(
                    select(Membership.user_id)
                    .where(Membership.workspace_id == workspace_id, Membership.role.in_(roles))
                    .order_by(Membership.user_id)
                )
            )
            run_after: datetime | None = None
            if kind == "failed":
                at = now()
                quiet: tuple[time, time] | None = None
                if quiet_start is not None and quiet_end is not None:
                    quiet = (quiet_start, quiet_end)
                release = release_at(at, tz_name, quiet)
                run_after = release if release > at else None
            for user_id in users:
                await JobQueue.enqueue(
                    s,
                    workspace_id=workspace_id,
                    type="publish_notice",
                    payload={
                        "post_id": str(post_id),
                        "user_id": str(user_id),
                        "round": round_,
                        "kind": kind,
                    },
                    run_after=run_after,
                    dedupe_key=f"publish_notice:{post_id}:{round_}:{user_id}",
                    max_attempts=MAX_ATTEMPTS,
                )
            return len(users)
    except Exception:
        log.warning("publish_notice_enqueue_failed", post_id=str(post_id), kind=kind)
        return 0
