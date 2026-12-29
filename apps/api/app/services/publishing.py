"""Publishing (FR-H3, FR-H4, NFR-R2): the exactly-once state machine. The scheduler tick
(app/workers/scheduler.py) moves posts approved -> scheduled -> publishing and recovers stopped
runs; the "publish" job runs publish_post. Every write repeats the expected status, so a post
that moved meanwhile (an undo, a settled run) is never overwritten, and an attempt is written as
`publishing` before the call, so a crash leaves it in doubt instead of sending it twice."""

import asyncio
import math
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any, cast

import structlog
from sqlalchemy import CursorResult, Executable, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.errors import AppError
from app.domain.assets import Asset
from app.domain.posts import Post, PostVariant
from app.domain.publishing import PublishAttempt
from app.domain.strategy import PLATFORM_NAMES as PLATFORM_NAMES  # moved; still importable here
from app.domain.strategy import Platform
from app.providers.publishers.aggregator import MEDIA_RULES, broken_rule, route_key
from app.providers.publishers.base import Media, PostSpec, Publisher, PublishError
from app.providers.registry import _release_slots
from app.providers.storage.base import Storage
from app.providers.storage.keys import CONTENT_TYPES, asset_key
from app.services import (
    analytics,
    asset_media,
    assets,
    audit,
    links,
    post_generation,
    rate_limit,
    social_accounts,
    webhooks,
)
from app.services.approval import notices
from app.services.post_generation import PLATFORM_RULES
from app.workers.queue import JobContext, JobQueue

log = structlog.get_logger()

RETRY_DELAYS = (60, 300, 1800)  # seconds before retries 1-3 of a variant in one round
MAX_RECOVERIES = 3  # per round; also indexes RETRY_DELAYS for in-doubt re-sends
# A publishes_ahead post waits this long once scheduled (or until its slot, if sooner), so the
# owner can still undo the approval (job 028: within 10 minutes) before the export runs.
UNDO_WINDOW = timedelta(minutes=10)
CLAIM_LIMIT = 100  # posts per tick step
IN_DOUBT = "Publishing stopped before it finished. Check {name} before you publish this post again."
RECOVERY_FAILED = "Publishing stopped and could not be resumed."
CANCELLED = "Publishing was cancelled."
BLOCKED = "Blocked by brand-safety checks: {codes}"
IMAGE_DELETED = "The image for {name} was deleted."
KEPT_FAILING = "{name} kept failing: {message}"
NO_VARIANTS = "The post has nothing to publish."
# Per connected account (FR-H4): 5 sends at once, then one per 72 minutes, so at most 25 a day.
PUBLISH_BUCKET_CAPACITY = 5
PUBLISH_BUCKET_INTERVAL = timedelta(minutes=72)


def lock_key(post_id: uuid.UUID) -> str:
    """The advisory lock a publish run holds on its post (hashtextextended(key, 0))."""
    return f"publish:{post_id}"


def bucket_key(brand_id: uuid.UUID, platform: str) -> str:
    """One connected account per brand per platform."""
    return f"publish_bucket:{brand_id}:{platform}"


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


MAYBE_LIVE = ("publishing", "succeeded", "unknown")  # the statuses of such an attempt


async def possibly_live(s: AsyncSession, post_id: uuid.UUID) -> bool:
    """Whether a variant of the post is or may be live: an attempt succeeded or is in doubt. Such
    a post never goes back to `scheduled`, where an undo could reopen it for review."""
    found = await s.scalar(
        select(PublishAttempt.id)
        .where(
            PublishAttempt.post_id == post_id,
            PublishAttempt.status.in_(MAYBE_LIVE),
        )
        .limit(1)
    )
    return found is not None


async def requeue(
    s: AsyncSession, workspace_id: uuid.UUID, post_id: uuid.UUID, delay: timedelta
) -> dict[str, Any]:
    """Enqueues the next "publish" job after `delay` (no commit); returns the post values that
    keep the post `publishing` under that job."""
    now = await s.scalar(select(func.now()))
    assert now is not None
    job = await JobQueue.enqueue(
        s,
        workspace_id=workspace_id,
        type="publish",
        payload={"post_id": str(post_id)},
        run_after=now + delay,
        max_attempts=3,
    )
    return {"publish_at": now + delay, "publish_job_id": job.id}


async def publish_post(
    engine: AsyncEngine,
    publishers: Mapping[Platform, Publisher],
    *,
    ctx: JobContext,
    post_id: uuid.UUID,
    storage: Storage | None = None,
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
            return await _publish(engine, publishers, ctx, post_id, storage)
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
    storage: Storage | None,
) -> dict[str, Any]:
    def outcome(name: str) -> dict[str, Any]:
        return {"outcome": name, "post_id": str(post_id)}

    async def settle(s: AsyncSession, name: str, **values: Any) -> dict[str, Any]:
        """The guarded post write, committed with the attempt writes before it (they record what
        happened either way); skipped when the post moved."""
        moved = not await _write(
            s, update(Post).where(*_guard(post_id, ctx.job_id)).values(**values)
        )
        if not moved and name in notices.KINDS:
            await notices.enqueue(s, post_id, name)
        if not moved and name == "published":
            await webhooks.enqueue(s, post_id, "post.published")
        if not moved and name == "failed":
            await webhooks.enqueue(s, post_id, "post.failed")
        if not moved and name in ("published", "exported"):
            audit.record(
                s, ctx.workspace_id, "post.published", None, post_id=str(post_id), outcome=name
            )
        await s.commit()
        return outcome("skipped" if moved else name)

    async def defer(s: AsyncSession, platform: Platform, wait: timedelta) -> dict[str, Any]:
        """The account's bucket is empty, or the slot has not come: nothing was sent or written; try
        again after `wait`."""
        log.info(
            "post_publish_deferred",
            post_id=str(post_id),
            platform=platform,
            wait_seconds=math.ceil(wait.total_seconds()),
        )
        if await possibly_live(s, post_id):
            values = await requeue(s, ctx.workspace_id, post_id, wait)
            return await settle(s, "deferred", **values)
        return await settle(
            s, "deferred", status="scheduled", publish_at=func.now() + wait, publish_job_id=None
        )

    async def take(s: AsyncSession, spec: PostSpec) -> timedelta | None:
        """A token from the account's bucket when the call goes to the aggregator."""
        if spec.aggregator_profile_key is None:
            return None
        return await rate_limit.take_bucket(
            s,
            bucket_key(spec.brand_id, spec.platform),
            PUBLISH_BUCKET_CAPACITY,
            PUBLISH_BUCKET_INTERVAL,
        )

    async with AsyncSession(engine, expire_on_commit=False) as s:
        post = await _locked_post(s, post_id, ctx.job_id)
        if post is None:
            return outcome("skipped")
        brand_id, scheduled_for, round_ = post.brand_id, post.slot.starts_at, post.publish_round
        recoveries = post.publish_recoveries
        variants = list(
            await s.scalars(
                select(PostVariant)
                .where(PostVariant.post_id == post_id)
                .order_by(PostVariant.created_at, PostVariant.id)
            )
        )
        if not variants:
            return await settle(s, "failed", status="failed", failure_reason=NO_VARIANTS)
    exported = False
    for v in variants:
        await ctx.raise_if_cancelled()
        platform = cast(Platform, v.platform)
        publisher, name = publishers[platform], PLATFORM_NAMES[platform]
        fields: dict[str, Any] = {"post_id": str(post_id), "platform": platform}
        if storage is not None:  # the review check made it already, unless that failed
            await fit_media(engine, storage, _asset_ids(v), platform)
        async with AsyncSession(engine, expire_on_commit=False) as s:
            # Re-checked under the row lock before every call: an undo stops the next variant.
            post = await _locked_post(s, post_id, ctx.job_id)
            if post is None:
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
            resend = latest is not None and latest.status == "publishing"  # in doubt
            # A re-send keeps its first call's route (NFR-C1); a new attempt takes today's.
            resend_via = latest.via_aggregator if latest is not None and resend else None
            spec = await _spec(s, v, brand_id, scheduled_for, resend_via)
            if latest is not None and resend:
                attempt = latest
                # Never re-sent once refused, or without a key the platform deduplicates.
                problem = _refusal(v, name, spec)
                if problem is not None or not publisher.supports_idempotency:
                    reason = await mark_unknown(s, attempt)
                    log.info("post_publish_failed", **fields, attempt_no=attempt.attempt_no)
                    return await settle(
                        s, "failed", status="failed", failure_reason=problem or reason
                    )
                if (wait := await take(s, spec)) is not None:
                    return await defer(s, platform, wait)  # stays in doubt with its key
            else:
                if post.export_ahead and spec.aggregator_profile_key is not None:
                    # Connected since it was scheduled as a ZIP: it goes live at its slot.
                    now = await s.scalar(select(func.now()))
                    assert now is not None
                    if now < scheduled_for:
                        await links.discard(s, v.id)  # never sent: no links tracked
                        return await defer(s, platform, scheduled_for - now)
                attempt = PublishAttempt(
                    workspace_id=v.workspace_id,
                    post_id=post_id,
                    post_variant_id=v.id,
                    platform=platform,
                    attempt_no=(latest.attempt_no if latest else 0) + 1,
                    round=round_,
                    status="publishing",
                    job_id=ctx.job_id,
                    via_aggregator=spec.aggregator_profile_key is not None,
                )
                attempt.idempotency_key = f"{v.id}:{attempt.attempt_no}"
                problem = _refusal(v, name, spec) or "; ".join(await publisher.validate(spec))
                if problem:
                    await links.discard(s, v.id)  # never sent: no links tracked
                    attempt.status, attempt.finished_at = "failed", func.now()
                    attempt.error_code, attempt.error_message = "validation_failed", problem
                    s.add(attempt)
                    log.info("post_publish_failed", **fields, attempt_no=attempt.attempt_no)
                    return await settle(s, "failed", status="failed", failure_reason=problem)
                if (wait := await take(s, spec)) is not None:
                    await links.discard(s, v.id)  # never sent: no links tracked
                    return await defer(s, platform, wait)
                s.add(attempt)
            await s.commit()  # write-ahead: the attempt exists before the call
        fields["attempt_no"] = attempt.attempt_no
        try:
            result = await publisher.publish(spec, attempt.idempotency_key)
        except PublishError as exc:
            async with AsyncSession(engine, expire_on_commit=False) as s:
                if resend:
                    # A refused re-send says nothing about the first call: the attempt stays in
                    # doubt and is re-sent with its key, until the round's recoveries run out.
                    if exc.retryable and recoveries < MAX_RECOVERIES:
                        log.info("post_publish_retry", **fields)
                        delay = timedelta(seconds=RETRY_DELAYS[recoveries])
                        values = await requeue(s, ctx.workspace_id, post_id, delay)
                        values["publish_recoveries"] = Post.publish_recoveries + 1
                        return await settle(s, "retry_scheduled", **values)
                    log.info("post_publish_failed", **fields)
                    reason = await mark_unknown(s, attempt)
                    return await settle(s, "failed", status="failed", failure_reason=reason)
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
                    if await possibly_live(s, post_id):  # another variant is live: stay publishing
                        values = await requeue(s, ctx.workspace_id, post_id, delay)
                        return await settle(s, "retry_scheduled", **values)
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
            if result.remote_id is not None and result.export_key is None:
                await analytics.schedule(s, attempt)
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
    s: AsyncSession,
    v: PostVariant,
    brand_id: uuid.UUID,
    scheduled_for: datetime,
    resend_via: bool | None,
) -> PostSpec:
    """The route is fixed here, before the write-ahead: `resend_via` is the in-doubt attempt's
    via_aggregator (kept as is); None for a new attempt, which checks the connection and media."""
    platform = cast(Platform, v.platform)
    resend = resend_via is not None
    text, first_comment, link = await links.rewrite(s, v, brand_id, scheduled_for, resend=resend)
    if resend_via is None:
        media, profile_key = await route_for(
            s, brand_id=brand_id, platform=platform, asset_ids=_asset_ids(v)
        )
    else:
        media = await media_for_all(s, _asset_ids(v), platform)
        profile_key = await social_accounts.profile_key(s, brand_id) if resend_via else None
    return PostSpec(
        workspace_id=v.workspace_id,
        brand_id=brand_id,
        post_id=v.post_id,
        post_variant_id=v.id,
        platform=platform,
        caption=post_generation.compose(platform, text, v.hashtags),
        first_comment=first_comment,
        link=link,
        alt_text=v.alt_text,
        ai_generated=v.ai_generated,
        scheduled_for=scheduled_for,
        media=media[0] if media else None,
        slides=tuple(media[1:]),
        aggregator_profile_key=profile_key,
        route_fixed=True,
    )


async def route_for(
    s: AsyncSession, *, brand_id: uuid.UUID, platform: Platform, asset_ids: Sequence[uuid.UUID]
) -> tuple[list[Media], bytes | None]:
    """A new attempt's media (the cover, then the slides) and route: the encrypted profile key
    while the platform is connected and all of it fits MEDIA_RULES, else None (export). Review
    (check_variant) shares it."""
    media = await media_for_all(s, asset_ids, platform)
    connected = await social_accounts.publish_key(s, brand_id, platform)
    return media, route_key(platform, connected, media)


def _asset_ids(v: PostVariant) -> list[uuid.UUID]:
    """The cover's id, then the slides'."""
    return [] if v.asset_id is None else [v.asset_id, *(uuid.UUID(i) for i in v.slides)]


async def media_for_all(
    s: AsyncSession, asset_ids: Sequence[uuid.UUID], platform: Platform
) -> list[Media]:
    """The media of a cover and its slides; none once any of them was deleted: a post goes out
    with exactly the photos that were approved, or not at all."""
    found = [m for i in asset_ids if (m := await media_for(s, i, platform)) is not None]
    return found if len(found) == len(asset_ids) else []


async def fit_media(
    engine: AsyncEngine, storage: Storage, asset_ids: Sequence[uuid.UUID], platform: Platform
) -> None:
    """FR-H5: makes the rendition a platform takes of each photo whose own ones break MEDIA_RULES
    (a WebP, an odd aspect, too many bytes), once. A photo that can't be made to fit, or not now,
    stays as it is, so the post is exported as before. Only a photo has renditions: a video is
    rendered to the platforms' specs, and a composite is drawn to its platform's canvas."""
    rule = MEDIA_RULES[platform]
    for asset_id in asset_ids:
        async with AsyncSession(engine, expire_on_commit=False) as s:
            found = await _sent_asset(s, asset_id, platform)
        if found is None or found[0].type != "image" or found[0].parent_id is not None:
            continue
        original, sent = found
        if (broken := broken_rule(platform, _media_of(sent))) is None:
            continue
        fields = {"asset_id": str(asset_id), "platform": platform, "rule": broken}
        try:
            out = await asyncio.to_thread(
                asset_media.fit_image,
                await storage.get(_media_of(sent).key),
                sent.ext,
                ratio=rule.ratio,
                max_bytes=rule.max_bytes,
            )
            made = Media("", "image/jpeg", out.ext, out.width, out.height, len(out.data))
            if broken_rule(platform, made) is not None:
                continue  # too small: making it bigger would only blur it
            async with AsyncSession(engine) as s:
                await assets.create_fit(s, storage, original, platform, out)
        except Exception as exc:
            log.warning("media_fit_failed", **fields, error=type(exc).__name__)
        else:
            log.info("media_fitted", **fields)


async def _media(s: AsyncSession, v: PostVariant) -> Media | None:
    return await media_for(s, v.asset_id, cast(Platform, v.platform))


async def media_for(
    s: AsyncSession, asset_id: uuid.UUID | None, platform: Platform
) -> Media | None:
    """What the platform gets: the rendition made to fit it (`fit_media`), else the one with its
    aspect, else the original; None without an image or once the original was deleted."""
    found = await _sent_asset(s, asset_id, platform)
    if found is None:
        return None
    return _media_of(found[1])


async def _sent_asset(
    s: AsyncSession, asset_id: uuid.UUID | None, platform: Platform
) -> tuple[Asset, Asset] | None:
    """The live original and the asset of it that `media_for` sends."""
    original = await s.scalar(select(Asset).where(Asset.id == asset_id, Asset.deleted_at.is_(None)))
    if original is None:
        return None
    fit, aspect = assets.fit_variant(platform), PLATFORM_RULES[platform].aspect
    rendition = await s.scalar(
        select(Asset)
        .where(
            Asset.parent_id == original.id,
            Asset.variant.in_([fit, aspect]),
            Asset.deleted_at.is_(None),
        )
        .order_by((Asset.variant == fit).desc(), Asset.id)
        .limit(1)
    )
    return original, rendition or original


def _media_of(asset: Asset) -> Media:
    key = asset_key(asset.workspace_id, asset.brand_id, asset.id, asset.ext)
    return Media(
        key, CONTENT_TYPES[asset.ext], asset.ext, asset.width, asset.height, asset.size_bytes
    )


def _refusal(v: PostVariant, name: str, spec: PostSpec) -> str | None:
    """Why the variant must never be sent, new attempt or re-send: block flags, then a missing
    or deleted image. A new attempt also needs publisher.validate."""
    codes = dict.fromkeys(f["code"] for f in v.review_flags if f["level"] == "block")
    if codes:
        return BLOCKED.format(codes=", ".join(codes))
    if v.visual_source != "none" and spec.media is None:
        return IMAGE_DELETED.format(name=name)
    if len(spec.caption) > (limit := PLATFORM_RULES[spec.platform].limit):
        return f"The {name} caption is over {limit} characters once its links are shortened."
    return None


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
