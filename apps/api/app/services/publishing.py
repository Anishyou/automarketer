"""Publishing (FR-H3, FR-H4, NFR-R2): the exactly-once state machine. The scheduler tick
(app/workers/scheduler.py) moves posts approved -> scheduled -> publishing and recovers stopped
runs; the "publish" job runs publish_post. Every write repeats the expected status, so a post
that moved meanwhile (an undo, a settled run) is never overwritten, and an attempt is written as
`publishing` before the call, so a crash leaves it in doubt instead of sending it twice."""

import uuid
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any, cast

import structlog
from sqlalchemy import CursorResult, Executable, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.errors import AppError
from app.domain.assets import Asset
from app.domain.posts import Post, PostVariant
from app.domain.publishing import PublishAttempt
from app.domain.strategy import Platform
from app.providers.publishers.base import Media, PostSpec, Publisher, PublishError
from app.providers.registry import _release_slots
from app.providers.storage.keys import CONTENT_TYPES, asset_key
from app.services import post_generation
from app.services.post_generation import PLATFORM_RULES
from app.workers.queue import JobContext

log = structlog.get_logger()

RETRY_DELAYS = (60, 300, 1800)  # seconds before retries 1-3 of a variant in one round
MAX_RECOVERIES = 3
CLAIM_LIMIT = 100  # posts per tick step
PLATFORM_NAMES = {
    "instagram": "Instagram",
    "facebook": "Facebook",
    "gbp": "Google Business Profile",
    "linkedin": "LinkedIn",
}
IN_DOUBT = "Publishing stopped before it finished. Check {name} before you publish this post again."
RECOVERY_FAILED = "Publishing stopped and could not be resumed."
CANCELLED = "Publishing was cancelled."
BLOCKED = "Blocked by brand-safety checks: {codes}"
IMAGE_DELETED = "The image for {name} was deleted."
KEPT_FAILING = "{name} kept failing: {message}"


def lock_key(post_id: uuid.UUID) -> str:
    """The advisory lock a publish run holds on its post (hashtextextended(key, 0))."""
    return f"publish:{post_id}"


async def _write(s: AsyncSession, stmt: Executable) -> bool:
    """Runs a guarded UPDATE; False when it matched no row."""
    return cast(CursorResult[Any], await s.execute(stmt)).rowcount == 1


async def mark_unknown(s: AsyncSession, attempt: PublishAttempt) -> str:
    """The in-doubt attempt becomes `unknown`; returns its reason. No commit."""
    reason = IN_DOUBT.format(name=PLATFORM_NAMES[attempt.platform])
    await _write(
        s,
        update(PublishAttempt)
        .where(PublishAttempt.id == attempt.id, PublishAttempt.status == "publishing")
        .values(
            status="unknown",
            error_code="outcome_unknown",
            error_message=reason,
            finished_at=func.now(),
        ),
    )
    return reason


async def settle_in_doubt(s: AsyncSession, post_id: uuid.UUID) -> str | None:
    """Every `publishing` attempt of the post becomes `unknown`; returns the first one's reason,
    None when there was none. No commit."""
    attempts = await s.scalars(
        select(PublishAttempt)
        .where(PublishAttempt.post_id == post_id, PublishAttempt.status == "publishing")
        .order_by(PublishAttempt.created_at, PublishAttempt.id)
    )
    reasons = [await mark_unknown(s, a) for a in attempts]
    return reasons[0] if reasons else None


async def publish_post(
    engine: AsyncEngine,
    publishers: Mapping[Platform, Publisher],
    *,
    ctx: JobContext,
    post_id: uuid.UUID,
) -> dict[str, Any]:
    """One run of the "publish" job. A session advisory lock on a connection of its own keeps a
    second run off the post (409 publish_busy, so the queue retries it)."""
    async with engine.connect() as conn:
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        try:
            locked = await conn.scalar(
                text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))"),
                {"key": lock_key(post_id)},
            )
            if not locked:
                raise AppError(
                    "publish_busy", 409, "This post is being published by another worker."
                )
            return await _publish(engine, publishers, ctx, post_id)
        finally:
            await _release_slots(conn)


def _guard(post_id: uuid.UUID, job_id: uuid.UUID) -> tuple[Any, ...]:
    return (Post.id == post_id, Post.status == "publishing", Post.publish_job_id == job_id)


async def _locked_post(s: AsyncSession, post_id: uuid.UUID, job_id: uuid.UUID) -> Post | None:
    """The post, row-locked, while it is still this run's to publish."""
    post: Post | None = await s.scalar(
        select(Post).where(*_guard(post_id, job_id)).with_for_update(of=Post)
    )
    return post


async def _publish(
    engine: AsyncEngine,
    publishers: Mapping[Platform, Publisher],
    ctx: JobContext,
    post_id: uuid.UUID,
) -> dict[str, Any]:
    def outcome(name: str) -> dict[str, Any]:
        return {"outcome": name, "post_id": str(post_id)}

    async def settle(s: AsyncSession, name: str, **values: Any) -> dict[str, Any]:
        """The guarded post write, committed with the attempt writes before it (they record what
        happened either way); skipped when the post moved."""
        moved = not await _write(
            s, update(Post).where(*_guard(post_id, ctx.job_id)).values(**values)
        )
        await s.commit()
        return outcome("skipped" if moved else name)

    async with AsyncSession(engine, expire_on_commit=False) as s:
        post = await _locked_post(s, post_id, ctx.job_id)
        if post is None:
            return outcome("skipped")
        brand_id, scheduled_for, round_ = post.brand_id, post.slot.starts_at, post.publish_round
        variants = list(
            await s.scalars(
                select(PostVariant)
                .where(PostVariant.post_id == post_id)
                .order_by(PostVariant.created_at, PostVariant.id)
            )
        )
    exported = False
    for v in variants:
        await ctx.raise_if_cancelled()
        platform = cast(Platform, v.platform)
        publisher, name = publishers[platform], PLATFORM_NAMES[platform]
        fields: dict[str, Any] = {"post_id": str(post_id), "platform": platform}
        async with AsyncSession(engine, expire_on_commit=False) as s:
            # Re-checked under the row lock before every call: an undo stops the next variant.
            if await _locked_post(s, post_id, ctx.job_id) is None:
                return outcome("skipped")
            latest = await s.scalar(
                select(PublishAttempt)
                .where(PublishAttempt.post_variant_id == v.id)
                .order_by(PublishAttempt.attempt_no.desc())
                .limit(1)
            )
            if latest is not None and latest.status == "succeeded":
                exported |= latest.export_key is not None  # live: never sent again
                continue
            spec = await _spec(s, v, brand_id, scheduled_for)
            if latest is not None and latest.status == "publishing":  # in doubt
                attempt = latest
                if not publisher.supports_idempotency:
                    reason = await mark_unknown(s, attempt)
                    log.info("post_publish_failed", **fields, attempt_no=attempt.attempt_no)
                    return await settle(s, "failed", status="failed", failure_reason=reason)
            else:
                attempt = PublishAttempt(
                    workspace_id=v.workspace_id,
                    post_id=post_id,
                    post_variant_id=v.id,
                    platform=platform,
                    attempt_no=(latest.attempt_no if latest else 0) + 1,
                    round=round_,
                    status="publishing",
                    job_id=ctx.job_id,
                )
                attempt.idempotency_key = f"{v.id}:{attempt.attempt_no}"
                problem = await _precheck(s, v, name, publisher, spec)
                if problem is not None:
                    attempt.status, attempt.finished_at = "failed", func.now()
                    attempt.error_code, attempt.error_message = "validation_failed", problem
                    s.add(attempt)
                    log.info("post_publish_failed", **fields, attempt_no=attempt.attempt_no)
                    return await settle(s, "failed", status="failed", failure_reason=problem)
                s.add(attempt)
            await s.commit()  # write-ahead: the attempt exists before the call
        fields["attempt_no"] = attempt.attempt_no
        try:
            result = await publisher.publish(spec, attempt.idempotency_key)
        except PublishError as exc:
            async with AsyncSession(engine, expire_on_commit=False) as s:
                if not await _finish(s, attempt, "failed", exc.code, exc.message):
                    return outcome("skipped")
                tries = await s.scalar(
                    select(func.count()).where(
                        PublishAttempt.post_variant_id == v.id,
                        PublishAttempt.round == attempt.round,
                    )
                )
                assert tries  # counts the attempt just failed
                if exc.retryable and tries <= len(RETRY_DELAYS):
                    log.info("post_publish_retry", **fields)
                    delay = timedelta(seconds=RETRY_DELAYS[tries - 1])
                    return await settle(
                        s,
                        "retry_scheduled",
                        status="scheduled",
                        publish_at=func.now() + delay,
                        publish_job_id=None,
                    )
                log.info("post_publish_failed", **fields)
                reason = exc.message
                if exc.retryable:
                    reason = KEPT_FAILING.format(name=name, message=exc.message)
                return await settle(s, "failed", status="failed", failure_reason=reason)
        async with AsyncSession(engine, expire_on_commit=False) as s:
            done = await _finish(
                s,
                attempt,
                "succeeded",
                remote_id=result.remote_id,
                url=result.url,
                export_key=result.export_key,
            )
            if not done:
                return outcome("skipped")
            await s.commit()
        exported |= result.export_key is not None
        log.info("post_exported" if result.export_key else "post_published", **fields)
    async with AsyncSession(engine, expire_on_commit=False) as s:
        status = "exported" if exported else "published"  # exported: manual posting remains
        return await settle(s, status, status=status)


async def _finish(
    s: AsyncSession,
    attempt: PublishAttempt,
    status: str,
    error_code: str | None = None,
    error_message: str | None = None,
    **values: Any,
) -> bool:
    """The guarded attempt write (no commit); False when the attempt is no longer publishing."""
    return await _write(
        s,
        update(PublishAttempt)
        .where(PublishAttempt.id == attempt.id, PublishAttempt.status == "publishing")
        .values(
            status=status,
            error_code=error_code,
            error_message=error_message,
            finished_at=func.now(),
            **values,
        ),
    )


async def _spec(
    s: AsyncSession, v: PostVariant, brand_id: uuid.UUID, scheduled_for: datetime
) -> PostSpec:
    platform = cast(Platform, v.platform)
    return PostSpec(
        workspace_id=v.workspace_id,
        brand_id=brand_id,
        post_id=v.post_id,
        post_variant_id=v.id,
        platform=platform,
        caption=post_generation.compose(platform, v.text, v.hashtags),
        first_comment=v.first_comment,
        link=v.link,
        alt_text=v.alt_text,
        ai_generated=v.ai_generated,
        scheduled_for=scheduled_for,
        media=await _media(s, v),
    )


async def _media(s: AsyncSession, v: PostVariant) -> Media | None:
    """The platform's rendition of the variant's image, else the original."""
    if v.asset_id is None:
        return None
    aspect = PLATFORM_RULES[cast(Platform, v.platform)].aspect
    asset = await s.scalar(
        select(Asset).where(
            Asset.parent_id == v.asset_id, Asset.variant == aspect, Asset.deleted_at.is_(None)
        )
    ) or await s.get(Asset, v.asset_id)
    if asset is None:
        return None
    key = asset_key(asset.workspace_id, asset.brand_id, asset.id, asset.ext)
    return Media(key, CONTENT_TYPES[asset.ext], asset.ext)


async def _precheck(
    s: AsyncSession, v: PostVariant, name: str, publisher: Publisher, spec: PostSpec
) -> str | None:
    """Why the variant must not be sent, in the order: block flags, deleted image, validate."""
    codes = dict.fromkeys(f["code"] for f in v.review_flags if f["level"] == "block")
    if codes:
        return BLOCKED.format(codes=", ".join(codes))
    if v.asset_id is None and v.visual_source != "none":
        return IMAGE_DELETED.format(name=name)
    if v.asset_id is not None:
        deleted = await s.scalar(select(Asset.deleted_at).where(Asset.id == v.asset_id))
        if deleted is not None:
            return IMAGE_DELETED.format(name=name)
    issues = await publisher.validate(spec)
    return "; ".join(issues) if issues else None


async def history(
    db: AsyncSession, workspace_id: uuid.UUID, post_id: uuid.UUID
) -> tuple[Post, list[PublishAttempt]]:
    """The post and its attempts by (created_at, id) (FR-H6)."""
    post = await post_generation.get(db, workspace_id, post_id)
    attempts = await db.scalars(
        select(PublishAttempt)
        .where(PublishAttempt.post_id == post_id)
        .order_by(PublishAttempt.created_at, PublishAttempt.id)
    )
    return post, list(attempts)
