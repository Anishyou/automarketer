"""Publish now (FR-H6, NFR-R2): a failed or scheduled post starts a new publish round. Nothing
live goes back to `scheduled` (the next tick claims it); a post that is or may be live stays
`publishing` under a new job, and an unknown outcome is only re-sent once the user confirms."""

import uuid
from datetime import timedelta
from typing import get_args

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain.posts import Post, PostVariant
from app.domain.publishing import PublishAttempt
from app.domain.strategy import Platform
from app.services import audit
from app.services.publishing import possibly_live, requeue

log = structlog.get_logger()

PUBLISHABLE = ("failed", "scheduled")


async def publish_now(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    confirm_unknown: bool,
    user_id: uuid.UUID | None = None,
) -> Post:
    post = await db.scalar(
        select(Post)
        .where(Post.id == post_id, Post.workspace_id == workspace_id)
        .with_for_update(of=Post)
    )
    if post is None:
        raise AppError("post_not_found", 404, "Post not found")
    if post.status not in PUBLISHABLE:
        raise AppError(
            "post_not_publishable",
            409,
            "This post can't be published now.",
            {"status": post.status},
        )
    variant = await db.scalar(select(PostVariant.id).where(PostVariant.post_id == post_id).limit(1))
    if variant is None:
        raise AppError("nothing_to_publish", 409, "The post has nothing to publish.")
    # clock_timestamp, not now(): a concurrent call waited on the lock after its transaction began.
    clock = await db.scalar(select(func.clock_timestamp()))
    assert clock is not None
    if post.status == "scheduled" and post.publish_at is not None and post.publish_at <= clock:
        # Already due: a repeat call changes nothing, but one that was due only as a ZIP may now go
        # live before its slot.
        post.export_ahead = False
        await db.commit()
        return post
    latest: dict[uuid.UUID, PublishAttempt] = {}
    for a in await db.scalars(
        select(PublishAttempt)
        .where(PublishAttempt.post_id == post_id)
        .order_by(PublishAttempt.created_at, PublishAttempt.id)
    ):
        latest[a.post_variant_id] = a
    unknown = {a.platform for a in latest.values() if a.status == "unknown"}
    if unknown and not confirm_unknown:
        raise AppError(
            "outcome_unknown",
            409,
            "We can't tell whether this post went out. Check the platform first.",
            {"platforms": [p for p in get_args(Platform) if p in unknown]},
        )
    post.publish_round += 1
    post.publish_recoveries = 0
    post.export_ahead = False
    post.failure_reason = None
    if await possibly_live(db, post_id):
        for key, value in (await requeue(db, workspace_id, post_id, timedelta(0))).items():
            setattr(post, key, value)
        post.status = "publishing"
    else:
        post.status = "scheduled"
        post.publish_at = await db.scalar(select(func.now()))
        post.publish_job_id = None
    audit.record(db, workspace_id, "post.publish_requested", user_id, post_id=str(post_id))
    await db.commit()
    log.info("post_publish_now", post_id=str(post_id), status=post.status, round=post.publish_round)
    return post
