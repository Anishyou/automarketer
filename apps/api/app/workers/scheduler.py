"""The scheduler tick (FR-H3): the worker runs it every 30 s. Nine steps, each in its own
transaction: schedule approved posts, reconcile publishing posts whose run stopped, claim due
posts with a "publish" job (these three on the database clock), enqueue the approval digests
that are due (FR-G6, on digest.now()), queue post_generation jobs for the slots of the next
WRITE_AHEAD days (FR-E1, post_generation.schedule, one transaction per workspace), recover the
posts whose rewrite or render died (FR-G3, FR-F8, review.recover), and plan further ahead for the
autopilot brands whose calendar runs out (FR-D5, calendar.top_up), approve what
autopilot announced a day ago (FR-G4, autopilot.run), and queue the weekly learnings that are due
(FR-I5, weekly_learnings.schedule). Rows are taken
FOR UPDATE SKIP LOCKED, so a second tick or worker never waits for or repeats the first. A workspace
being deleted is left alone in every step (FR-L5)."""

from collections.abc import Mapping
from datetime import timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.domain.accounts import not_deleting
from app.domain.calendar import CalendarSlot
from app.domain.jobs import FINISHED, Job, JobStatus
from app.domain.posts import Post, PostVariant
from app.domain.social_accounts import SocialAccount
from app.domain.strategy import Platform
from app.providers.publishers.base import Publisher
from app.services import post_generation, review, webhooks, weekly_learnings
from app.services.approval import autopilot, digest, notices
from app.services.publishing import (
    CANCELLED,
    CLAIM_LIMIT,
    MAX_RECOVERIES,
    RECOVERY_FAILED,
    UNDO_WINDOW,
    lock_key,
    possibly_live,
    requeue,
    settle_in_doubt,
)
from app.services.strategy import calendar
from app.workers.queue import JobQueue

# Unconnected, these are posted by hand, so their ZIP goes out ahead of the slot. The other
# platforms wait for it: their account may still be connected by then.
AHEAD_UNCONNECTED: frozenset[Platform] = frozenset({"linkedin"})


async def tick(engine: AsyncEngine, *, publishers: Mapping[Platform, Publisher]) -> dict[str, int]:
    return {
        "scheduled": await _schedule(engine, publishers),
        "reconciled": await _reconcile(engine),
        "claimed": await _claim(engine),
        "digests": await digest.schedule(engine),
        "post_jobs": await post_generation.schedule(engine),
        "recovered": await review.recover(engine),
        "top_ups": await calendar.top_up(engine),
        "auto_approved": await autopilot.run(engine),
        "learnings": await weekly_learnings.schedule(engine),
    }


def _changed(result: Any) -> bool:
    return cast(CursorResult[Any], result).rowcount == 1


async def _schedule(engine: AsyncEngine, publishers: Mapping[Platform, Publisher]) -> int:
    """approved -> scheduled at the slot time; when every variant goes out ahead, at the slot or
    after UNDO_WINDOW, whichever is sooner. The round's state is derived again, so a post
    undone and approved again starts clean."""
    async with AsyncSession(engine) as s, s.begin():
        rows = (
            await s.execute(
                select(Post.id, Post.brand_id, CalendarSlot.starts_at)
                .join(CalendarSlot, CalendarSlot.id == Post.slot_id)
                .where(Post.status == "approved", not_deleting(Post.workspace_id))
                .order_by(Post.created_at, Post.id)
                .limit(CLAIM_LIMIT)
                .with_for_update(of=Post, skip_locked=True)
            )
        ).all()
        platforms: dict[Any, list[str]] = {post_id: [] for post_id, _, _ in rows}
        found = await s.execute(
            select(PostVariant.post_id, PostVariant.platform).where(
                PostVariant.post_id.in_(platforms)
            )
        )
        for post_id, platform in found:
            platforms[post_id].append(platform)
        connected = {
            (brand_id, platform)
            for brand_id, platform in await s.execute(
                select(SocialAccount.brand_id, SocialAccount.platform).where(
                    SocialAccount.brand_id.in_({brand_id for _, brand_id, _ in rows}),
                    SocialAccount.disconnected_at.is_(None),
                )
            )
        }
        count = 0
        for post_id, brand_id, starts_at in rows:
            unconnected = {
                p
                for p in platforms[post_id]
                if p in AHEAD_UNCONNECTED and (brand_id, p) not in connected
            }
            ahead = all(
                p in unconnected or publishers[cast(Platform, p)].publishes_ahead
                for p in platforms[post_id]
            )
            result = await s.execute(
                update(Post)
                .where(Post.id == post_id, Post.status == "approved")
                .values(
                    status="scheduled",
                    publish_at=func.least(starts_at, func.now() + UNDO_WINDOW)
                    if ahead
                    else starts_at,
                    export_ahead=ahead and bool(unconnected),
                    publish_round=Post.publish_round + 1,
                    publish_recoveries=0,
                    publish_job_id=None,
                    failure_reason=None,
                )
            )
            count += _changed(result)
        return count


async def _reconcile(engine: AsyncEngine) -> int:
    """publishing posts whose job is gone or finished: a new publish job when a variant is or
    may be live (in-doubt attempts stay publishing for it), else back to scheduled; failed once
    the job was cancelled or recoveries ran out."""
    async with AsyncSession(engine) as s, s.begin():
        rows = (
            await s.execute(
                select(Post.id, Post.workspace_id, Post.publish_recoveries, Job.status)
                .outerjoin(Job, Job.id == Post.publish_job_id)
                .where(
                    Post.status == "publishing",
                    or_(Post.publish_job_id.is_(None), Job.status.in_(FINISHED)),
                    not_deleting(Post.workspace_id),
                )
                .order_by(Post.publish_at, Post.id)
                .limit(CLAIM_LIMIT)
                .with_for_update(of=Post, skip_locked=True)
            )
        ).all()
        count = 0
        for post_id, workspace_id, recoveries, job_status in rows:
            # A transaction lock that never waits: a run still holding the post is left alone.
            if not await s.scalar(
                text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": lock_key(post_id)},
            ):
                continue
            guard = update(Post).where(Post.id == post_id, Post.status == "publishing")
            if job_status is JobStatus.cancelled or recoveries >= MAX_RECOVERIES:
                reason = await settle_in_doubt(s, post_id)
                if reason is None:
                    reason = CANCELLED if job_status is JobStatus.cancelled else RECOVERY_FAILED
                result = await s.execute(guard.values(status="failed", failure_reason=reason))
                if _changed(result):
                    await notices.enqueue(s, post_id, "failed")
                    await webhooks.enqueue(s, post_id, "post.failed")
            elif await possibly_live(s, post_id):
                values = await requeue(s, workspace_id, post_id, timedelta(0))
                result = await s.execute(
                    guard.values(**values, publish_recoveries=Post.publish_recoveries + 1)
                )
            else:
                result = await s.execute(
                    guard.values(
                        status="scheduled",
                        publish_at=func.now(),
                        publish_job_id=None,
                        publish_recoveries=Post.publish_recoveries + 1,
                    )
                )
            count += _changed(result)
        return count


async def _claim(engine: AsyncEngine) -> int:
    """Due scheduled posts -> publishing, each with its "publish" job in the same transaction."""
    async with AsyncSession(engine) as s, s.begin():
        rows = (
            await s.execute(
                select(Post.id, Post.workspace_id)
                .where(
                    Post.status == "scheduled",
                    Post.publish_at <= func.now(),
                    not_deleting(Post.workspace_id),
                )
                .order_by(Post.publish_at, Post.id)
                .limit(CLAIM_LIMIT)
                .with_for_update(of=Post, skip_locked=True)
            )
        ).all()
        count = 0
        for post_id, workspace_id in rows:
            savepoint = await s.begin_nested()
            job = await JobQueue.enqueue(
                s,
                workspace_id=workspace_id,
                type="publish",
                payload={"post_id": str(post_id)},
                max_attempts=3,
            )
            result = await s.execute(
                update(Post)
                .where(Post.id == post_id, Post.status == "scheduled")
                .values(status="publishing", publish_job_id=job.id)
            )
            if _changed(result):
                await savepoint.commit()
                count += 1
            else:
                await savepoint.rollback()
        return count
