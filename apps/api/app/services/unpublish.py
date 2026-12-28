"""Unpublish (FR-H6): remove a live post from one platform through the publishing partner. The
attempt stays `succeeded` and gets `unpublished_at`; the post's status, its numbers so far and
its short links are left alone. Synchronous: one partner call while the member waits."""

import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import cast

import structlog
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.errors import AppError
from app.domain.posts import Post
from app.domain.publishing import PublishAttempt
from app.domain.strategy import PLATFORM_NAMES, Platform
from app.providers.publishers.aggregator import MESSAGES, UNPUBLISHABLE
from app.providers.publishers.base import Publisher, PublishError
from app.providers.registry import _release_slots
from app.services import audit, social_accounts
from app.services.publishing import lock_key

log = structlog.get_logger()

NOT_FOUND = ("post_not_found", 404, "Post not found")


def unpublishable(a: PublishAttempt) -> bool:
    """Live on a platform the partner can remove it from, and not removed yet."""
    return (
        a.status == "succeeded"
        and a.via_aggregator
        and a.remote_id is not None
        and a.export_key is None
        and a.unpublished_at is None
        and a.platform in UNPUBLISHABLE
    )


async def unpublish(
    db: AsyncSession,
    publishers: Mapping[Platform, Publisher],
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    platform: Platform,
    user_id: uuid.UUID,
) -> datetime:
    """When the post was removed from `platform`. Holds the publish lock on a connection of its
    own, so a publish run and a second unpublish can't run on the post meanwhile."""
    engine = cast(AsyncEngine, db.bind)
    async with engine.connect() as conn:
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        try:
            locked = await conn.scalar(
                text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))"),
                {"key": lock_key(post_id)},
            )
            if not locked:
                raise AppError("publish_busy", 409, "This post is being published.")
            return await _unpublish(db, publishers, workspace_id, post_id, platform, user_id)
        finally:
            await _release_slots(conn)


async def _unpublish(
    db: AsyncSession,
    publishers: Mapping[Platform, Publisher],
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    platform: Platform,
    user_id: uuid.UUID,
) -> datetime:
    name = PLATFORM_NAMES[platform]
    brand_id = await db.scalar(
        select(Post.brand_id).where(Post.id == post_id, Post.workspace_id == workspace_id)
    )
    if brand_id is None:
        raise AppError(*NOT_FOUND)
    attempt = await db.scalar(
        select(PublishAttempt)
        .where(
            PublishAttempt.post_id == post_id,
            PublishAttempt.workspace_id == workspace_id,
            PublishAttempt.platform == platform,
            PublishAttempt.status == "succeeded",
        )
        .order_by(PublishAttempt.attempt_no.desc())
        .limit(1)
    )
    if attempt is not None and attempt.unpublished_at is not None:
        return attempt.unpublished_at  # already removed: nothing to send
    if attempt is None or not unpublishable(attempt):
        raise AppError(
            "not_unpublishable",
            409,
            f"We can't remove this post from {name}. Delete it in the {name} app.",
        )
    key = await social_accounts.profile_key(db, brand_id)
    if key is None:
        message = MESSAGES["account_disconnected"].format(name=name)
        raise AppError("account_disconnected", 409, message)
    attempt_id, remote_id = attempt.id, attempt.remote_id
    assert remote_id is not None
    await db.commit()  # no row lock held over the partner call
    try:
        await publishers[platform].delete(
            remote_id, brand_id=brand_id, platform=platform, aggregator_profile_key=key
        )
    except PublishError as exc:
        raise AppError(exc.code, 502, exc.message) from None
    stamped: datetime | None = await db.scalar(
        update(PublishAttempt)
        .where(PublishAttempt.id == attempt_id, PublishAttempt.unpublished_at.is_(None))
        .values(unpublished_at=func.now())
        .returning(PublishAttempt.unpublished_at)
    )
    if stamped is not None:
        audit.record(
            db,
            workspace_id,
            "post.unpublished",
            user_id,
            post_id=str(post_id),
            platform=platform,
        )
    await db.commit()
    if stamped is None:  # removed meanwhile, or the attempt is gone
        stamped = await db.scalar(
            select(PublishAttempt.unpublished_at).where(PublishAttempt.id == attempt_id)
        )
        if stamped is None:
            raise AppError(*NOT_FOUND)
        return stamped
    log.info("post_unpublished", post_id=str(post_id), platform=platform, user_id=str(user_id))
    return stamped
