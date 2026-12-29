"""The review queue (FR-G1..G4): the queue, approve, reject with regeneration, edits as
ReviewEvents, undo, retry and bulk approve, the review_check, post_regeneration and photo_repick
jobs, and the tick's recovery of posts whose job died. Every ReviewEvent adds 1 to posts.version.
This module owns the moves into and out of `needs_review`;
job 029 (the publisher) owns approved -> scheduled -> publishing -> published/failed."""

import contextlib
import re
import unicodedata
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import structlog
from sqlalchemy import exists, func, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import aliased, contains_eager

from app.core.errors import AppError
from app.core.safe_http import SafeHttpClient
from app.domain.accounts import Workspace, not_deleting
from app.domain.assets import Asset
from app.domain.brands import Brand, BrandProfile
from app.domain.calendar import CalendarSlot
from app.domain.jobs import FINISHED, Job, JobStatus
from app.domain.posts import Post, PostVariant
from app.domain.reviews import ReviewEvent
from app.domain.strategy import Platform
from app.domain.video import VideoScript
from app.providers.publishers.base import Publisher
from app.providers.registry import ProviderRegistry, serving
from app.providers.storage.base import Storage
from app.services import (
    alternatives,
    assets,
    brand_profile,
    links,
    post_generation,
    video_render,
    webhooks,
)
from app.services.compliance import gate
from app.services.compliance.gate import ReviewFlag
from app.services.post_generation import HASHTAG, PLATFORM_RULES
from app.workers.queue import JobContext, JobQueue

log = structlog.get_logger()

UNDO_WINDOW = timedelta(minutes=10)
MAX_AHEAD = timedelta(days=366)
RECOVER_LIMIT = 100  # the most posts one tick recovers
RECOVER_DELAY = timedelta(minutes=10)  # a short provider outage has passed by then
# A check retries infrastructure errors (a moderation outage becomes a moderation_failed flag,
# which retry clears); a regeneration's provider failures are not retryable.
ATTEMPTS = {
    "review_check": post_generation.CHECK_ATTEMPTS,
    "post_regeneration": 1,
    "video_render": post_generation.RENDER_ATTEMPTS,
}
SENT_BACK = ("reject", "regenerate")  # both leave the post `rejected` until it is rewritten
UNDOABLE = {
    "approved": ("approve",),
    "scheduled": ("approve",),
    "rejected": SENT_BACK,
    "skipped": ("skip",),
}
EDIT_FIELDS = ("text", "hashtags", "first_comment", "alt_text", "asset_id", "slides")
RECHECK = ReviewFlag(level="block", code=gate.RECHECK_PENDING, message=gate.RECHECK_MESSAGE)
SKIPPED = {"outcome": "skipped"}
CHOSEN_BY_REVIEWER = "Chosen by a reviewer."


def now() -> datetime:
    """The current time; tests replace it."""
    return datetime.now(UTC)


@dataclass(frozen=True)
class VariantChange:
    """One variant's edit; None means unchanged. `hashtags` are already in their stored form."""

    platform: Platform
    text: str | None = None
    hashtags: list[str] | None = None
    first_comment: str | None = None  # "" clears it
    alt_text: str | None = None
    asset_id: uuid.UUID | None = None
    slide_ids: list[uuid.UUID] | None = None  # a carousel's photos after the first; [] is one photo


def stored_hashtags(tags: list[str]) -> list[str]:
    """Tags as stored: NFKC, one leading "#" removed. Raises ValueError for a tag that is not a
    hashtag or a repeat (compared like the gate compares text)."""
    out = [unicodedata.normalize("NFKC", t).removeprefix("#") for t in tags]
    for tag in out:
        if not re.fullmatch(HASHTAG, tag) or any(unicodedata.category(c) == "Cf" for c in tag):
            raise ValueError(f"{tag!r} is not a hashtag")
    if len({gate._norm(t) for t in out}) != len(out):
        raise ValueError("hashtags must not repeat")
    return out


async def queue(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> tuple[list[Post], uuid.UUID | None, list[tuple[uuid.UUID, int, str]]]:
    """FR-G1: the needs_review posts, soonest first, keyset-paged on (starts_at, id); and the
    needs_review count and time zone per brand. The cursor may be any post of the workspace, so a
    page survives its last item being approved."""
    in_review = (Post.workspace_id == workspace_id, Post.status == "needs_review")
    query = select(Post).join(Post.slot).options(contains_eager(Post.slot)).where(*in_review)
    if brand_id is not None:
        query = query.where(Post.brand_id == brand_id)
    if cursor is not None:
        at = (
            await db.execute(
                select(CalendarSlot.starts_at, Post.id)
                .select_from(Post)
                .join(Post.slot)
                .where(Post.id == cursor, Post.workspace_id == workspace_id)
            )
        ).first()
        if at is None:
            raise AppError("invalid_cursor", 422, "This page link is out of date. Start again.")
        query = query.where(tuple_(CalendarSlot.starts_at, Post.id) > tuple_(at[0], at[1]))
    found = list(await db.scalars(query.order_by(CalendarSlot.starts_at, Post.id).limit(limit + 1)))
    page = found[:limit]
    counts = await db.execute(
        select(Post.brand_id, func.count(), Brand.timezone)
        .join(Brand, Brand.id == Post.brand_id)
        .where(*in_review)
        .group_by(Post.brand_id, Brand.timezone)
        .order_by(Post.brand_id)
    )
    waiting = [(b, n, tz) for b, n, tz in counts]
    return page, page[-1].id if len(found) > limit else None, waiting


async def approve(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    post_id: uuid.UUID,
    version: int,
    *,
    channel: str = "app",
) -> Post:
    """FR-G1, FR-G4: approves a post without blocks. It schedules nothing: job 029 picks it up."""
    post = await _lock(db, workspace_id, post_id)
    await _approve(db, post, user_id, version, channel=channel)
    await db.commit()
    log.info("post_approved", post_id=str(post_id), version=post.version, channel=channel)
    return post


async def skip(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    post_id: uuid.UUID,
    version: int,
    *,
    channel: str,
) -> Post:
    """FR-G7: this version won't go out. Block flags do not stop a skip."""
    post = await _lock(db, workspace_id, post_id)
    _check_open(post, version)
    post.status = "skipped"
    post.pending_job_id = None
    _event(db, post, "skip", user_id, channel=channel)
    await db.commit()
    log.info("post_skipped", post_id=str(post_id), version=post.version, channel=channel)
    return post


async def approve_many(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    entries: Sequence[tuple[uuid.UUID, int]],
) -> tuple[list[uuid.UUID], list[dict[str, Any]]]:
    """FR-G4: approve on each (post_id, base_version) in one transaction; the approved ids and the
    skipped ones with the code approve would answer, both in request order."""
    found = {
        p.id: p
        for p in await db.scalars(
            select(Post)
            .where(Post.workspace_id == workspace_id, Post.id.in_([e[0] for e in entries]))
            .order_by(Post.id)  # one lock order for every caller
            .with_for_update(of=Post)
        )
    }
    approved: list[uuid.UUID] = []
    skipped: list[dict[str, Any]] = []
    for post_id, version in entries:
        try:
            post = found.get(post_id)
            if post is None:
                raise _not_found()
            await _approve(db, post, user_id, version)
            approved.append(post_id)
        except AppError as exc:
            skipped.append({"post_id": post_id, "code": exc.code, "message": exc.message})
    await db.commit()
    log.info("posts_bulk_approved", approved=len(approved), skipped=len(skipped))
    return approved, skipped


async def reject(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    post_id: uuid.UUID,
    version: int,
    reasons: list[str],
    note: str | None,
) -> Post:
    """FR-G3: records the reasons and queues a regeneration of the post in place."""
    post = await _lock(db, workspace_id, post_id)
    _check_open(post, version)
    post.status = "rejected"
    note = note if note is not None and note.strip() else None
    _event(db, post, "reject", user_id, reasons=reasons, note=note)
    await _enqueue(db, post, "post_regeneration")
    await db.commit()
    log.info("post_rejected", post_id=str(post_id), version=post.version, reasons=len(reasons))
    return post


async def rewrite(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    post_id: uuid.UUID,
    version: int,
    feedback: str,
) -> Post:
    """FR-E8: the post written again as `feedback` asks, with the same photos. Like a reject, it
    can be undone until the new version arrives."""
    post = await _lock(db, workspace_id, post_id)
    _check_open(post, version)
    post.status = "rejected"
    _event(db, post, "regenerate", user_id, note=feedback)
    await _enqueue(db, post, "post_regeneration")
    await db.commit()
    log.info("post_rewrite_asked", post_id=str(post_id), version=post.version)
    return post


async def rerender(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    post_id: uuid.UUID,
    version: int,
    script: VideoScript,
) -> Post:
    """FR-F7: the post's video made again from a reviewer's script. The post waits in `generating`
    and keeps the old video until the new one is ready, and for good when it can't be made."""
    post = await _lock(db, workspace_id, post_id)
    _check_open(post, version)
    variant, old = await video_render.video_of(db, post)
    for asset_id in dict.fromkeys(s.asset_id for s in script.scenes):
        if (await _usable_asset(db, post, asset_id)).source == "generated":
            raise AppError("asset_not_usable", 422, "Videos are made only from real photos.")
    post.status = "generating"
    before, after = old.model_dump(mode="json"), script.model_dump(mode="json")
    _event(db, post, "edit", user_id, diff=[_entry("video", variant.platform, before, after)])
    await post_generation.enqueue_render(db, post, [], script)
    await db.commit()
    log.info("post_video_asked", post_id=str(post_id), version=post.version)
    return post


async def edit(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    post_id: uuid.UUID,
    version: int,
    starts_at: datetime | None,
    changes: Sequence[VariantChange],
) -> tuple[Post, Job | None]:
    """FR-G2: one `edit` event with a diff of the changed fields, or nothing when no stored value
    changes. Edited variants wait for a review_check job."""
    post = await _lock(db, workspace_id, post_id)
    _check_open(post, version)
    diff: list[dict[str, Any]] = []
    # The same instant in any offset is no change, and is not validated.
    moved = starts_at if starts_at is not None and starts_at != post.slot.starts_at else None
    if moved is not None:
        # Differences only, so year 1 or 9999 inputs cannot overflow.
        if not timedelta(0) < moved - now() <= MAX_AHEAD:
            raise AppError(
                "invalid_schedule_time", 422, "Pick a time in the future, at most 366 days ahead."
            )
        diff.append(_entry("starts_at", None, post.slot.starts_at, moved))
    variants = {v.platform: v for v in post.variants}
    planned: list[tuple[PostVariant, dict[str, Any]]] = []
    for change in changes:
        variant = variants.get(change.platform)
        if variant is None:
            raise AppError("variant_not_found", 422, f"This post has no {change.platform} version.")
        values = await _variant_values(db, post, variant, change)
        changed = [f for f in EDIT_FIELDS if f in values and values[f] != getattr(variant, f)]
        diff += [_entry(f, change.platform, getattr(variant, f), values[f]) for f in changed]
        if changed:
            planned.append((variant, values))
    if not diff:
        return post, None
    if moved is not None:
        await db.execute(
            select(CalendarSlot.id).where(CalendarSlot.id == post.slot_id).with_for_update()
        )
        post.slot.starts_at = moved.astimezone(UTC)
    for variant, values in planned:
        await _change(db, variant, values)
        await alternatives.mark_chosen(db, variant, now())
    _event(db, post, "edit", user_id, diff=diff)
    job = await _settle(db, post)
    await db.commit()
    log.info("post_edited", post_id=str(post_id), version=post.version, changes=len(diff))
    return post, job


async def undo(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    post_id: uuid.UUID,
    *,
    channel: str = "app",
) -> tuple[Post, Job | None]:
    """Takes an approve, reject or skip back within 10 minutes; a pending regeneration then
    skips."""
    post = await _lock(db, workspace_id, post_id)
    latest = await db.scalar(
        select(ReviewEvent)
        .where(ReviewEvent.post_id == post.id)
        .order_by(ReviewEvent.id.desc())
        .limit(1)
    )
    if (
        latest is None
        or latest.kind not in UNDOABLE.get(post.status, ())
        or now() - latest.created_at > UNDO_WINDOW
    ):
        raise AppError(
            "undo_unavailable", 409, "This can no longer be undone.", {"status": post.status}
        )
    post.status = "needs_review"
    _event(db, post, "undo", user_id, channel=channel)
    job = await _settle(db, post)
    await db.commit()
    log.info("post_undone", post_id=str(post_id), version=post.version)
    return post, job


async def retry(db: AsyncSession, workspace_id: uuid.UUID, post_id: uuid.UUID) -> tuple[Post, Job]:
    """The job the post waits for when it is still queued or running, else a new one for the
    current version (no event). A variant whose moderation could not run (a provider outage the
    gate turns into a flag) or whose platform check depends on state outside its content
    (connection, renditions) waits for a new check. A `generating` post gets its video_render job
    again, avoiding what the last one avoided."""
    post = await _lock(db, workspace_id, post_id)
    failed = [
        v
        for v in post.variants
        if post.status == "needs_review"
        and (_holds(v, gate.MODERATION_FAILED) or _holds(v, gate.PLATFORM_VALIDATION))
    ]
    for v in failed:
        v.review_flags = [RECHECK.model_dump(mode="json")]
    if post.status == "needs_review" and _waiting(post):
        kind = "review_check"
    elif post.status == "rejected":
        kind = "post_regeneration"
    elif post.status == "generating":
        kind = "video_render"
    else:
        raise AppError(
            "nothing_to_retry", 409, "This post isn't waiting for a job.", {"status": post.status}
        )
    job = None
    if post.pending_job_id is not None and not failed:
        job = await db.scalar(
            select(Job).where(
                Job.id == post.pending_job_id,
                Job.type == kind,
                Job.status.in_([JobStatus.queued, JobStatus.running]),
                Job.cancel_requested.is_(False),  # a job being cancelled will not deliver
            )
        )
    if job is None:
        if kind == "video_render":
            last = await db.get(Job, post.pending_job_id) if post.pending_job_id else None
            avoid = [uuid.UUID(a) for a in (last.payload.get("avoid", []) if last else [])]
            script = last.payload.get("script") if last else None
            job = await post_generation.enqueue_render(
                db, post, avoid, VideoScript.model_validate(script) if script else None
            )
        else:
            job = await _enqueue(db, post, kind)
        await db.commit()
        log.info("post_retried", post_id=str(post_id), job_id=str(job.id))
    else:  # one that waits, for the tick's delay or a backoff, starts now
        await db.execute(
            update(Job)
            .where(Job.id == job.id, Job.status == JobStatus.queued, Job.run_after > func.now())
            .values(run_after=func.now())
        )
        await db.commit()
    return post, job


async def recover(engine: AsyncEngine) -> int:
    """The tick's sixth step (FR-G3, FR-F8), for posts whose job finished without delivering or is
    gone (purged). A rejected post whose slot is more than RECOVER_DELAY ahead gets its rewrite
    queued again, once per UTC day, unless someone cancelled it; a generating post falls back to
    its interim photo. Returns the posts recovered."""
    async with AsyncSession(engine) as db, db.begin():
        at, day = (await db.execute(select(func.now(), post_generation.TODAY))).one()
        tried = aliased(Job)
        tried_today = exists().where(
            tried.workspace_id == Post.workspace_id,
            tried.dedupe_key == func.concat("post_regeneration:", Post.id, ":", day),
        )
        stopped = (Job.id.is_(None) | Job.status.in_(FINISHED)) & (
            (Post.status == "generating")
            | (
                (Post.status == "rejected")
                & (CalendarSlot.starts_at > at + RECOVER_DELAY)  # it would start after its time
                & Job.status.is_distinct_from(JobStatus.cancelled)
                & ~tried_today
            )
        )
        locked = list(
            await db.scalars(
                select(Post.id)
                .join(CalendarSlot, CalendarSlot.id == Post.slot_id)
                .outerjoin(Job, Job.id == Post.pending_job_id)
                .where(stopped, not_deleting(Post.workspace_id))
                .order_by(CalendarSlot.starts_at, Post.id)
                .limit(RECOVER_LIMIT)
                .with_for_update(of=Post, skip_locked=True)
            )
        )
        if not locked:
            return 0
        # Read again: the first statement saw the jobs as they were before its locks, so a job a
        # retry had just queued would look missing.
        found = (
            await db.execute(
                select(Post, Job)
                .join(CalendarSlot, CalendarSlot.id == Post.slot_id)
                .outerjoin(Job, Job.id == Post.pending_job_id)
                .where(Post.id.in_(locked), stopped)
            )
        ).all()
        for post, job in found:
            if post.status == "generating":
                await video_render.recover(db, post, job)
            else:
                key = f"post_regeneration:{post.id}:{day}"
                await _enqueue(
                    db, post, "post_regeneration", run_after=at + RECOVER_DELAY, dedupe_key=key
                )
    if found:
        log.info("posts_recovered", posts=len(found))
    return len(found)


async def recheck(
    engine: AsyncEngine,
    registry: ProviderRegistry,
    storage: Storage,
    http: SafeHttpClient,
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    version: int,
    job_id: uuid.UUID,
    ctx: JobContext,
    publishers: Mapping[Platform, Publisher],
) -> dict[str, Any]:
    """FR-G2, FR-E5: the gate again on the variants holding recheck_pending. A post that moved on
    (another event, a status change) keeps what it has."""
    async with AsyncSession(engine) as db:
        post = await _read(db, workspace_id, post_id)
        if post is None or post.status != "needs_review" or post.version != version:
            return SKIPPED
        waiting = [v for v in post.variants if _holds(v, gate.RECHECK_PENDING)]
        brand_id, starts_at, slot_id = post.brand_id, post.slot.starts_at, post.slot_id
        current = await brand_profile.get(db, workspace_id, post.brand_id)
        slides = {v.id: await post_generation.slides_of(db, v) for v in waiting}
        ids = [v.asset_id for v in waiting if v.asset_id is not None]
        assets = {
            a.id: a
            for a in await db.scalars(
                select(Asset).where(Asset.id.in_(ids), Asset.deleted_at.is_(None))
            )
        }
    profile = BrandProfile.model_validate(current.fields)
    flags: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for v in waiting:
        with serving(slot_id):
            found = await post_generation.check_variant(
                registry,
                http,
                storage,
                profile=profile,
                platform=cast(Platform, v.platform),
                text=v.text,
                hashtags=v.hashtags,
                first_comment=v.first_comment,
                alt_text=v.alt_text,
                link=v.link,  # the stored link, not the brand's current website
                asset=assets.get(v.asset_id) if v.asset_id is not None else None,
                slides=slides[v.id],
                ai_generated=v.ai_generated,
                workspace_id=workspace_id,
                job_id=job_id,
                publishers=publishers,
                engine=engine,
                brand_id=brand_id,
                scheduled_for=starts_at,
            )
        flags[v.id] = [f.model_dump(mode="json") for f in found]
        await ctx.raise_if_cancelled()
    async with AsyncSession(engine) as db:
        post = await _read(db, workspace_id, post_id, lock=True)
        if post is None or post.status != "needs_review" or post.version != version:
            return SKIPPED
        for v in post.variants:
            if v.id in flags:
                v.review_flags = flags[v.id]
        post.pending_job_id = None
        await db.commit()
    return {"outcome": "checked", "post_id": str(post_id)}


async def regenerate(
    engine: AsyncEngine,
    registry: ProviderRegistry,
    storage: Storage,
    http: SafeHttpClient,
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    version: int,
    job_id: uuid.UUID,
    ctx: JobContext,
    publishers: Mapping[Platform, Publisher],
) -> dict[str, Any]:
    """FR-G3, FR-E8: a new version of a rejected post in place, written with the latest reject's
    reasons and note, or with the changes a reviewer asked for on the photos it has; a video
    draft waits in `generating` for its video_render job. The rendered video or overlay composite
    it replaces is soft-deleted. An undo or another event first makes it skip."""
    async with AsyncSession(engine) as db:
        post = await _read(db, workspace_id, post_id)
        if post is None or post.status != "rejected" or post.version != version:
            return SKIPPED
        rejected = await db.scalar(
            select(ReviewEvent)
            .where(ReviewEvent.post_id == post_id, ReviewEvent.kind.in_(SENT_BACK))
            .order_by(ReviewEvent.id.desc())
            .limit(1)
        )
        slot = post.slot
        old = next((v for v in post.variants if v.platform == slot.platform), None)
        old_asset = await db.get(Asset, old.asset_id) if old and old.asset_id else None
        kept = None
        if rejected is not None and rejected.kind == "regenerate" and old is not None:
            kept = await _kept(db, old, old_asset)
    if rejected is None or old is None:
        return SKIPPED
    reasons = rejected.reasons or []
    asked = rejected.kind == "regenerate"
    video = old_asset if old_asset is not None and assets.is_rendered(old_asset) else None
    avoid: list[uuid.UUID] = []
    if "bad_image" in reasons and old_asset is not None:
        # An overlay composite's photo is its parent; any other variant asset is an original.
        avoid = (
            assets.scene_ids(video)
            if video is not None
            else [old_asset.parent_id or old_asset.id, *(uuid.UUID(i) for i in old.slides)]
        )
    with serving(slot.id):
        values = await post_generation.draft(
            engine,
            registry,
            storage,
            http,
            workspace_id=workspace_id,
            slot=slot,
            job_id=job_id,
            ctx=ctx,
            publishers=publishers,
            feedback=None if asked else {"reasons": reasons, "note": rejected.note},
            avoid_assets=avoid,
            changes={"asked": rejected.note, "current": old.text} if asked else None,
            kept=kept,
        )
    try:
        async with AsyncSession(engine) as db:
            await brand_profile._lock_brand(db, workspace_id, slot.brand_id)
            post = await _read(db, workspace_id, post_id, lock=True)
            if post is None or post.status != "rejected" or post.version != version:
                await post_generation.discard_overlay(engine, values.asset_id)
                return SKIPPED
            variant = next(v for v in post.variants if v.id == old.id)
            for name, value in values.columns().items():
                setattr(variant, name, value)
            post.status = "needs_review"
            post.pending_job_id = None
            _event(db, post, "regenerated", None)
            if values.as_video:
                post.status = "generating"
                await post_generation.enqueue_render(db, post, avoid)
            else:
                await webhooks.enqueue(db, post.id, "post.needs_review")
            if old_asset is not None and (video is not None or old_asset.variant == assets.OVERLAY):
                # superseded by the new version
                await post_generation.discard_video(db, old_asset.id)
            await db.commit()
    except BaseException:
        with contextlib.suppress(Exception):  # no variant stored it; the original error wins
            await post_generation.discard_overlay(engine, values.asset_id)
        raise
    log.info("post_regenerated", post_id=str(post_id), version=version + 1)
    return {"outcome": "regenerated", "post_id": str(post_id)}


async def _kept(
    db: AsyncSession, variant: PostVariant, asset: Asset | None
) -> post_generation.Kept | None:
    """What a rewrite keeps. None for a video, whose text layers change with the text, and for a
    photo that is gone."""
    if asset is not None and asset.parent_id is not None:
        asset = await db.get(Asset, asset.parent_id)
    if asset is None or asset.type != "image" or asset.deleted_at is not None:
        return None
    return post_generation.Kept(
        photo=asset,
        slides=[a for a in await post_generation.slides_of(db, variant) if a.deleted_at is None],
        alt_text=variant.alt_text,
        reason=variant.visual_reason,
    )


async def repick(
    engine: AsyncEngine, workspace_id: uuid.UUID, brand_id: uuid.UUID, ctx: JobContext
) -> dict[str, Any]:
    """FR-N2: the owner's photos into the brand's drafts in review that show a crawled photo, or an
    AI image or nothing for lack of a real one. The swap is a system `edit`, so the reviewer sees
    the new photo before approving. The copy stays; the alt text becomes the photo's when it has
    one."""
    async with AsyncSession(engine) as db:
        post_ids = await _repick_candidates(db, workspace_id, brand_id)
    swapped = 0
    for post_id in post_ids:
        await ctx.raise_if_cancelled()
        async with AsyncSession(engine) as db:
            post = await _read(db, workspace_id, post_id, lock=True)
            if post is None or post.status != "needs_review":
                continue
            variants = [v for v in post.variants if await _repickable(db, v)]
            if not variants:
                continue
            photos = await post_generation._real_photos(
                db, workspace_id, brand_id, (), 1 + max(len(v.slides) for v in variants)
            )
            if not photos or photos[0].source != "owner":
                continue
            photo = photos[0]
            described = assets.alt_text_ok(photo.alt_text)
            diff = [_entry("asset_id", v.platform, v.asset_id, photo.id) for v in variants]
            if described:
                diff += [
                    _entry("alt_text", v.platform, v.alt_text, photo.alt_text) for v in variants
                ]
            slides = {v.id: [str(p.id) for p in photos[1 : 1 + len(v.slides)]] for v in variants}
            diff += [
                _entry("slides", v.platform, v.slides, slides[v.id])
                for v in variants
                if slides[v.id] != v.slides
            ]
            for v in variants:
                await _change(
                    db,
                    v,
                    {
                        "asset_id": photo.id,
                        "slides": slides[v.id],
                        "visual_source": "owner",
                        "ai_generated": False,
                        "visual_reason": post_generation.OWNER_PHOTO_ARRIVED,
                        **({"alt_text": photo.alt_text} if described else {}),
                    },
                )
            _event(db, post, "edit", None, diff=diff)
            await _settle(db, post)
            await db.commit()
        swapped += 1
    log.info("visuals_repicked", brand_id=str(brand_id), posts=swapped)
    return {"outcome": "repicked", "posts": swapped}


async def _repick_candidates(
    db: AsyncSession, workspace_id: uuid.UUID, brand_id: uuid.UUID
) -> list[uuid.UUID]:
    return list(
        await db.scalars(
            select(Post.id)
            .where(
                Post.workspace_id == workspace_id,
                Post.brand_id == brand_id,
                Post.status == "needs_review",
            )
            .order_by(Post.id)
        )
    )


async def _repickable(db: AsyncSession, variant: PostVariant) -> bool:
    if variant.visual_reason == CHOSEN_BY_REVIEWER:
        return False
    asset = await db.get(Asset, variant.asset_id) if variant.asset_id is not None else None
    if asset is not None and assets.is_rendered(asset):
        return False
    return variant.visual_source == "crawled" or (
        variant.visual_source in ("generated", "none")
        and variant.visual_reason.startswith(
            (post_generation.NO_PHOTO_GENERATED, post_generation.NO_PHOTO_NONE)
        )
    )


def _not_found() -> AppError:
    return AppError("post_not_found", 404, "Post not found")


async def _read(
    db: AsyncSession, workspace_id: uuid.UUID, post_id: uuid.UUID, *, lock: bool = False
) -> Post | None:
    query = select(Post).where(Post.id == post_id, Post.workspace_id == workspace_id)
    # of=Post: the joined slot would otherwise make Postgres refuse the lock.
    return await db.scalar(query.with_for_update(of=Post) if lock else query)


async def _lock(db: AsyncSession, workspace_id: uuid.UUID, post_id: uuid.UUID) -> Post:
    # The row can go between authorize and the lock.
    if (post := await _read(db, workspace_id, post_id, lock=True)) is None:
        raise _not_found()
    return post


def _check_open(post: Post, version: int) -> None:
    if post.status != "needs_review":
        raise AppError(
            "post_not_in_review",
            409,
            "This post is no longer waiting for review.",
            {"status": post.status},
        )
    if post.version != version:
        raise AppError(
            "post_version_conflict",
            409,
            "Someone changed this post. Reload it and try again.",
            {"current_version": post.version},
        )


async def _approve(
    db: AsyncSession,
    post: Post,
    user_id: uuid.UUID | None,
    version: int,
    *,
    channel: str = "app",
    client: str | None = None,
) -> None:
    _check_open(post, version)
    if blocked := await _blocks(db, post):
        raise AppError(
            "post_blocked", 409, "Fix the blocking flags before approving.", {"flags": blocked}
        )
    post.status = "approved"
    post.pending_job_id = None
    _event(db, post, "approve", user_id, channel=channel, client=client)


async def _blocks(db: AsyncSession, post: Post) -> list[str]:
    """The block flags, plus block:no_visual for a visual that has gone and block:slide_deleted
    for a carousel's other photo."""
    slides = {v.id: [uuid.UUID(i) for i in v.slides] for v in post.variants}
    ids = [v.asset_id for v in post.variants if v.asset_id is not None]
    ids += [i for s in slides.values() for i in s]
    live = set(
        await db.scalars(select(Asset.id).where(Asset.id.in_(ids), Asset.deleted_at.is_(None)))
    )
    keys: list[str] = []
    for v in post.variants:
        keys += [f"block:{f['code']}" for f in v.review_flags if f["level"] == "block"]
        if v.visual_source != "none" and v.asset_id not in live:
            keys.append(f"block:{gate.NO_VISUAL}")
        if not live.issuperset(slides[v.id]):
            keys.append("block:slide_deleted")
    return list(dict.fromkeys(keys))


def _event(
    db: AsyncSession,
    post: Post,
    kind: str,
    actor_id: uuid.UUID | None,
    *,
    channel: str = "app",
    **values: Any,
) -> None:
    post.version += 1
    post.auto_approve_at = None  # FR-G4: autopilot announced the version before
    db.add(
        ReviewEvent(
            workspace_id=post.workspace_id,
            post_id=post.id,
            actor_id=actor_id,
            kind=kind,
            version=post.version,
            channel=channel,
            **values,
        )
    )


def _holds(variant: PostVariant, code: str) -> bool:
    return any(f["code"] == code for f in variant.review_flags)


def _waiting(post: Post) -> bool:
    return any(_holds(v, gate.RECHECK_PENDING) for v in post.variants)


async def _enqueue(
    db: AsyncSession,
    post: Post,
    kind: str,
    *,
    run_after: datetime | None = None,
    dedupe_key: str | None = None,
) -> Job:
    job = await JobQueue.enqueue(
        db,
        workspace_id=post.workspace_id,
        type=kind,
        payload={"post_id": str(post.id), "version": post.version},
        run_after=run_after,
        # Only recover passes one: a dead job must not block a new one, and the version makes old
        # ones skip.
        dedupe_key=dedupe_key,
        max_attempts=ATTEMPTS[kind],
    )
    post.pending_job_id = job.id
    return job


async def _settle(db: AsyncSession, post: Post) -> Job | None:
    """A post in needs_review with a variant waiting for the gate gets a review_check job for its
    version; otherwise it waits for nothing."""
    if post.status == "needs_review" and _waiting(post):
        return await _enqueue(db, post, "review_check")
    post.pending_job_id = None
    return None


async def _change(db: AsyncSession, variant: PostVariant, values: dict[str, Any]) -> None:
    """Writes `values`; the variant then waits for the gate, and an overlay composite it no longer
    shows is soft-deleted."""
    replaced = (
        await db.get(Asset, variant.asset_id)
        if "asset_id" in values and variant.asset_id is not None
        else None
    )
    for name, value in values.items():
        setattr(variant, name, value)
    variant.review_flags = [RECHECK.model_dump(mode="json")]
    if replaced is not None and replaced.variant == assets.OVERLAY:
        await post_generation.discard_video(db, replaced.id)


async def _variant_values(
    db: AsyncSession, post: Post, variant: PostVariant, change: VariantChange
) -> dict[str, Any]:
    """The variant's values after `change`, in their stored form; raises for a value the platform
    or the asset rules refuse."""
    platform = change.platform
    rule = PLATFORM_RULES[platform]
    values: dict[str, Any] = {}
    if change.text is not None:
        values["text"] = change.text
    if change.hashtags is not None:
        if len(change.hashtags) > rule.max_tags:
            raise AppError(
                "too_many_hashtags",
                422,
                f"{platform} takes at most {rule.max_tags} hashtags.",
                {"limit": rule.max_tags},
            )
        values["hashtags"] = change.hashtags
    if change.first_comment is not None:
        values["first_comment"] = change.first_comment or None
        if values["first_comment"] is not None and not rule.first_comment:
            raise AppError(
                "first_comment_not_supported", 422, f"{platform} posts have no first comment."
            )
    if change.alt_text is not None:
        values["alt_text"] = change.alt_text
    if change.asset_id is not None and change.asset_id != variant.asset_id:
        asset = await _usable_asset(db, post, change.asset_id)
        if change.alt_text is None:
            if not assets.alt_text_ok(asset.alt_text):
                raise AppError("alt_text_required", 422, "Describe the new image: add an alt text.")
            values["alt_text"] = asset.alt_text
        values.update(
            asset_id=asset.id,
            visual_source=asset.source,
            ai_generated=asset.source == "generated",
            visual_reason=CHOSEN_BY_REVIEWER,
        )
    elif "text" in values and values["text"] != variant.text and variant.asset_id is not None:
        current = await db.get(Asset, variant.asset_id)
        if current is not None and current.variant == assets.OVERLAY:
            # FR-E4: the composite shows the old hook, so the post goes back to its plain photo.
            values["asset_id"] = current.parent_id
    values.update(await _slide_values(db, post, variant, change, values))
    length = links.published_length(
        platform,
        values.get("text", variant.text),
        values.get("hashtags", variant.hashtags),
        variant.link,
    )
    if length > rule.limit:  # each link counted as the short URL it is sent as
        raise AppError(
            "caption_too_long",
            422,
            f"The {platform} caption is over {rule.limit} characters.",
            {"limit": rule.limit, "length": length},
        )
    return values


async def _slide_values(
    db: AsyncSession,
    post: Post,
    variant: PostVariant,
    change: VariantChange,
    values: dict[str, Any],
) -> dict[str, Any]:
    """FR-E2: the slides after an edit, and whether any photo of the post is AI made. A new first
    photo that was a slide leaves the slides."""
    if change.slide_ids is None and "asset_id" not in values:
        return {}
    cover = await db.get(Asset, values.get("asset_id", variant.asset_id) or uuid.UUID(int=0))
    first = None if cover is None else str(cover.parent_id or cover.id)
    if change.slide_ids is None:
        ids = [i for i in variant.slides if i != first]
    else:
        ids = [str(i) for i in change.slide_ids]
        if ids and not PLATFORM_RULES[change.platform].carousel:
            raise AppError(
                "carousel_not_supported", 422, f"{change.platform} posts show only one photo."
            )
        if ids and (cover is None or cover.type != "image"):
            raise AppError("carousel_needs_photo", 422, "Pick the first photo before adding more.")
        if first in ids or len(set(ids)) != len(ids):
            raise AppError("photo_repeated", 422, "Each photo can be in the post once.")
    generated = cover is not None and cover.source == "generated"
    for i in ids:
        if i in variant.slides:  # already in the post, whatever happened to it since
            slide = await db.get(Asset, uuid.UUID(i))
        else:
            slide = await _usable_asset(db, post, uuid.UUID(i))
        generated |= slide is not None and slide.source == "generated"
    # Slides the reviewer picked are theirs, like a photo they picked: repick leaves them alone.
    chosen = {} if ids == variant.slides else {"visual_reason": CHOSEN_BY_REVIEWER}
    return {"slides": ids, "ai_generated": generated, **chosen}


async def _usable_asset(db: AsyncSession, post: Post, asset_id: uuid.UUID) -> Asset:
    """An original, live image of the post's brand; generated only when the workspace uses AI
    images (FR-N2). One error for every refusal, so ids can't be probed."""
    asset = await db.scalar(
        select(Asset).where(
            Asset.id == asset_id,
            Asset.workspace_id == post.workspace_id,
            Asset.brand_id == post.brand_id,
            Asset.parent_id.is_(None),
            Asset.type == "image",
            Asset.deleted_at.is_(None),
        )
    )
    if asset is not None and asset.source == "generated":
        ai_images = await db.scalar(
            select(Workspace.ai_images).where(Workspace.id == post.workspace_id)
        )
        if ai_images == "never":
            asset = None
    if asset is None:
        raise AppError("asset_not_usable", 422, "That image can't be used for this post.")
    return asset


def _entry(field: str, platform: str | None, old: Any, new: Any) -> dict[str, Any]:
    def plain(value: Any) -> Any:
        if isinstance(value, datetime):
            return value.astimezone(UTC).isoformat()
        return str(value) if isinstance(value, uuid.UUID) else value

    return {"field": field, "platform": platform, "from": plain(old), "to": plain(new)}
