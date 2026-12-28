"""Slideshow video posts (FR-E2, FR-F1, FR-F2, FR-F8): the video_render job renders a `generating`
post's real photos with the VideoProvider, stores the MP4 as an asset and makes it the variant's
visual. A video that can't be made falls back to the interim photo (outcome `fallback`); either
way the post then waits for review. Each attempt that reaches the render is charged to the daily
renders cap (FR-L3)."""

import asyncio
import uuid
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal, cast

import structlog
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.errors import AppError
from app.core.safe_http import SafeHttpClient
from app.core.settings import get_settings
from app.domain.assets import Asset
from app.domain.brands import BrandProfile
from app.domain.jobs import Job, JobStatus
from app.domain.posts import Post, PostVariant
from app.domain.social_accounts import SocialAccount
from app.domain.strategy import Platform
from app.domain.video import VideoScene, VideoScript
from app.providers.publishers.base import Publisher
from app.providers.registry import ProviderRegistry, serving
from app.providers.storage.base import ObjectNotFound, Storage
from app.providers.storage.keys import asset_key
from app.providers.text.base import ProviderError
from app.providers.video import ffmpeg
from app.providers.video.base import Scene, SlideshowSpec, VideoProvider
from app.providers.video.templates import DEFAULT, template
from app.services import (
    assets,
    brand_profile,
    post_generation,
    quotas,
    video_script,
    webhooks,
)
from app.services.compliance import gate
from app.services.compliance.gate import ReviewFlag
from app.services.post_generation import CHECK_ATTEMPTS, MIN_SCENES, RENDER_ATTEMPTS
from app.workers.queue import JobCancelled, JobContext, JobQueue

log = structlog.get_logger()

MAX_CANDIDATES = 10
MAX_PHOTOS = 5
TITLE_MAX, HANDLE_MAX = 80, 40  # SlideshowSpec's limits
VIDEO_ASPECT: dict[Platform, Literal["9:16", "1:1", "16:9"]] = {
    "instagram": "9:16",
    "facebook": "1:1",
    "gbp": "16:9",
    "linkedin": "1:1",
}
RENDERED = "Slideshow video of {n} real photos."
FAILED = "Planned as a video, but the video couldn't be made, so it is one photo."
FALLBACKS = {
    "too_few_photos": (
        "Planned as a video, but fewer than 3 photos could be used, so it is one photo."
    ),
    "moderation_unavailable": (
        "Planned as a video, but the photos couldn't be checked, so it is one photo."
    ),
    "quota_exceeded": "Planned as a video, but today's video limit is reached, so it is one photo.",
    "request_limit": (
        "Planned as a video, but today's request limit is reached, so it is one photo."
    ),
    "photo_deleted": "Planned as a video, but one of its photos was deleted, so it is one photo.",
    "photo_unusable": (
        "Planned as a video, but one of its photos couldn't be used, so it is one photo."
    ),
    "cancelled": "Planned as a video, but the video was cancelled, so it is one photo.",
    "render_failed": FAILED,
    "output_invalid": FAILED,
}
# A video a reviewer changed: the one before stays.
EARLIER = "The new video couldn't be made, so this is the earlier one."
EARLIER_FOR = {
    "quota_exceeded": "Today's video limit is reached, so this is the earlier video.",
    "request_limit": "Today's request limit is reached, so this is the earlier video.",
    "photo_deleted": "One of the photos was deleted, so this is the earlier video.",
    "photo_unusable": "One of the photos couldn't be used, so this is the earlier video.",
    "cancelled": "The new video was cancelled, so this is the earlier one.",
}
# The one before went with a photo someone deleted meanwhile.
GONE = "The video was deleted with one of its photos. Pick a photo for this post."
SKIPPED = {"outcome": "skipped"}


class Fallback(Exception):
    """The job writes the one-photo post with this code's sentence instead of a video."""

    def __init__(self, code: str, error_code: str | None) -> None:
        super().__init__(code)
        self.code = code
        self.error_code = error_code


def name_for(post_id: uuid.UUID, version: int) -> str:
    return f"slideshow-{post_id}-v{version}.mp4"


async def render(
    engine: AsyncEngine,
    registry: ProviderRegistry,
    storage: Storage,
    http: SafeHttpClient,
    video: VideoProvider,
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    version: int,
    avoid: Sequence[uuid.UUID],
    script: VideoScript | None = None,
    ctx: JobContext,
    publishers: Mapping[Platform, Publisher],
) -> dict[str, Any]:
    """The job: skip, reuse an earlier attempt's video or make one, check it, attach it; or fall
    back to the interim photo. A post that moved on (status, version) keeps what it has."""
    async with AsyncSession(engine) as db:
        post = await _post(db, workspace_id, post_id, version, ctx.job_id)
        variant = _variant(post) if post is not None else None
        if post is None or variant is None:
            return SKIPPED
        brand_id, slot_id, starts_at = post.brand_id, post.slot_id, post.slot.starts_at
        current = await brand_profile.get(db, workspace_id, brand_id)
        made = await db.scalar(_stored(post).limit(1))
    profile = BrandProfile.model_validate(current.fields)
    platform = cast(Platform, variant.platform)
    stored = [made] if made is not None else []
    cancelled = False
    try:
        if made is None:
            made = await _make(
                engine,
                registry,
                storage,
                video,
                ctx,
                workspace_id=workspace_id,
                post=post,
                variant=variant,
                profile=profile,
                avoid=avoid,
                script=script,
                name=name_for(post_id, version),
            )
            stored.append(made)
        # A photo deleted while this job ran; soft_delete takes the video along after the store.
        if await _scene_gone(engine, made):
            raise Fallback("photo_deleted", None)
        with serving(slot_id):
            flags = await post_generation.check_variant(
                registry,
                http,
                storage,
                profile=profile,
                platform=platform,
                text=variant.text,
                hashtags=variant.hashtags,
                first_comment=variant.first_comment,
                alt_text=variant.alt_text,
                link=variant.link,
                asset=made,
                ai_generated=variant.ai_generated,
                workspace_id=workspace_id,
                job_id=ctx.job_id,
                publishers=publishers,
                engine=engine,
                brand_id=brand_id,
                scheduled_for=starts_at,
            )
    except Fallback as exc:
        code, error_code = exc.code, exc.error_code
    except JobCancelled:
        code, error_code, cancelled = "cancelled", JobCancelled.__name__, True
    except Exception as exc:
        if await ctx.queue.cancel_requested(ctx.job_id):  # the queue would end it cancelled
            code, error_code, cancelled = "cancelled", _code_of(exc), True
        elif isinstance(exc, AppError) and exc.code == quotas.QUOTA_EXCEEDED:
            code, error_code = "request_limit", exc.code  # the gate's requests cap; never retried
        elif ctx.attempt < RENDER_ATTEMPTS:
            raise  # the queue retries; a stored video is reused by name
        else:
            code, error_code = "render_failed", _code_of(exc)
    else:
        return await _attach(engine, ctx, workspace_id, post_id, version, variant.id, made, flags)
    # The code only, never the exception text (it may carry ffmpeg's stderr or a path).
    log.warning("video_render_fallback", post_id=str(post_id), code=code, error_code=error_code)
    async with AsyncSession(engine) as db:
        post = await _post(db, workspace_id, post_id, version, ctx.job_id, lock=True)
        if post is not None:
            await _fall_back(db, post, code)
        for asset in stored:
            await post_generation.discard_video(db, asset.id)
        await db.commit()
    if cancelled:
        raise JobCancelled
    return {"outcome": "fallback", "code": code} if post is not None else SKIPPED


async def video_of(db: AsyncSession, post: Post) -> tuple[PostVariant, VideoScript]:
    """The variant with the slideshow we made, and its script; 409 for any other post."""
    for v in post.variants:
        asset = await db.get(Asset, v.asset_id) if v.asset_id is not None else None
        script = assets.script_of(asset) if asset is not None and not asset.deleted_at else None
        if script is not None:
            return v, script
    raise AppError("not_a_video", 409, "This post has no video to change.")


async def read(
    db: AsyncSession, workspace_id: uuid.UUID, post_id: uuid.UUID
) -> tuple[Platform, str, VideoScript]:
    """The platform, the frame's aspect and the script of a post's video."""
    variant, script = await video_of(db, await post_generation.get(db, workspace_id, post_id))
    platform = cast(Platform, variant.platform)
    return platform, VIDEO_ASPECT[platform], script


async def preview(
    db: AsyncSession,
    storage: Storage,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    style: str,
    scene: VideoScene,
) -> bytes:
    """FR-F7: one scene as a PNG, drawn by the code that draws it for the render."""
    post = await post_generation.get(db, workspace_id, post_id)
    variant, _ = await video_of(db, post)
    script = VideoScript(template=style, scenes=[scene])
    found = await _photos(db, workspace_id, post.brand_id, script)
    current = await brand_profile.get(db, workspace_id, post.brand_id)
    font = await _font(db, storage, workspace_id, post.brand_id)
    photo = await _bytes(storage, found[0]) if found and not _too_big(found[0]) else None
    if photo is None:
        raise AppError("asset_not_usable", 422, "This photo can't be used.")
    spec = SlideshowSpec(
        aspect=VIDEO_ASPECT[cast(Platform, variant.platform)],
        scenes=[Scene(image=photo, duration_s=3, caption=scene.caption)],
        template=template(style),
        colour=_colour(BrandProfile.model_validate(current.fields)),
        font=font,
    )
    try:
        return await asyncio.to_thread(ffmpeg.frame, spec)
    except ProviderError:
        raise AppError("asset_not_usable", 422, "This photo can't be used.") from None


def _colour(profile: BrandProfile) -> str | None:
    return profile.colours.value[0] if profile.colours.value else None


async def recover(db: AsyncSession, post: Post, job: Job | None) -> None:
    """The tick's fallback (review.recover) for a locked `generating` post whose job ended without
    delivering or is gone, in the caller's transaction. It never renders again: a render that
    crashed its worker would do so every time."""
    code = "cancelled" if job is not None and job.status is JobStatus.cancelled else "render_failed"
    error_code = job.error.get("code") if job is not None and job.error else None
    log.warning("video_render_fallback", post_id=str(post.id), code=code, error_code=error_code)
    for asset in (await db.scalars(_stored(post))).all():
        await post_generation.discard_video(db, asset.id)
    await _fall_back(db, post, code)


async def _fall_back(db: AsyncSession, post: Post, code: str) -> None:
    """The post waits for review on its interim photo, or on the video it had."""
    if (variant := _variant(post)) is not None:
        shown = await db.get(Asset, variant.asset_id) if variant.asset_id is not None else None
        if shown is None or not assets.is_rendered(shown):
            variant.visual_reason = FALLBACKS[code]
        elif shown.deleted_at is not None:
            variant.visual_reason = GONE
        else:
            variant.visual_reason = EARLIER_FOR.get(code, EARLIER)
    post.status = "needs_review"
    post.pending_job_id = None
    if variant is not None and any(f["code"] == gate.RECHECK_PENDING for f in variant.review_flags):
        # An edit's check gave way to this render, so the kept version still needs one.
        check = await JobQueue.enqueue(
            db,
            workspace_id=post.workspace_id,
            type="review_check",
            payload={"post_id": str(post.id), "version": post.version},
            max_attempts=CHECK_ATTEMPTS,
        )
        post.pending_job_id = check.id
    await webhooks.enqueue(db, post.id, "post.needs_review")


async def _make(
    engine: AsyncEngine,
    registry: ProviderRegistry,
    storage: Storage,
    video: VideoProvider,
    ctx: JobContext,
    *,
    workspace_id: uuid.UUID,
    post: Post,
    variant: PostVariant,
    profile: BrandProfile,
    avoid: Sequence[uuid.UUID],
    script: VideoScript | None,
    name: str,
) -> Asset:
    """Candidates, moderation, the script, the charged render and the store. A reviewer's
    `script` decides the photos and the words."""
    platform = cast(Platform, variant.platform)
    brand_id = post.brand_id
    async with AsyncSession(engine) as db:
        interim = None
        if variant.asset_id is not None:
            interim = await db.scalar(
                select(Asset).where(
                    *_live(workspace_id, brand_id),
                    Asset.id == variant.asset_id,
                    Asset.type == "image",
                )
            )
        if script is not None:
            candidates = await _photos(db, workspace_id, brand_id, script)
        else:
            skip = [*avoid, *([variant.asset_id] if variant.asset_id else [])]
            others = await post_generation._real_photos(
                db, workspace_id, brand_id, skip, MAX_CANDIDATES
            )
            candidates = [*([interim] if interim else []), *others]
        handle = await db.scalar(
            select(SocialAccount.handle)
            .where(
                SocialAccount.workspace_id == workspace_id,
                SocialAccount.brand_id == brand_id,
                SocialAccount.platform == platform,
                SocialAccount.disconnected_at.is_(None),
            )
            .order_by(SocialAccount.created_at.desc())
            .limit(1)
        )
        style = script.template if script is not None else await _last_template(db, post)
        logo = await _newest(db, workspace_id, brand_id, Asset.type == "logo")
        font = await _font(db, storage, workspace_id, brand_id)
    photos: dict[uuid.UUID, tuple[Asset, bytes]] = {}
    for photo in candidates:
        if script is None and len(photos) == MAX_PHOTOS:
            break
        if _too_big(photo):
            continue
        data = await _bytes(storage, photo)
        if data is not None and await _usable(registry, ctx, data):
            photos[photo.id] = (photo, data)
    if script is not None:
        scenes = script.scenes
        if any(s.asset_id not in photos for s in scenes):  # never fewer than they asked for
            raise Fallback("photo_unusable", None)
    else:
        scenes = [VideoScene(asset_id=i) for i in photos]
    if len(scenes) < MIN_SCENES:
        raise Fallback("too_few_photos", None)
    if script is None:
        order = video_script.cycled(list(photos))
        shows = [photos[i][0].alt_text for i in order]
        with serving(post.slot_id):
            words = await video_script.write(engine, registry, ctx, post, variant.text, shows)
        if words is not None:
            scenes = [
                VideoScene(asset_id=i, **w.model_dump()) for i, w in zip(order, words, strict=True)
            ]
    made = VideoScript(template=template(style).id, scenes=scenes)

    logo_data = await _bytes(storage, logo) if logo is not None else None
    if logo_data and not await _usable(registry, ctx, logo_data):
        logo_data = None  # left out, like a logo the renderer can't decode
    title = profile.name.value
    spec = SlideshowSpec(
        aspect=VIDEO_ASPECT[platform],
        scenes=[
            Scene(
                image=photos[s.asset_id][1],
                duration_s=video_script.seconds(s.caption),
                caption=s.caption,
            )
            for s in scenes
        ],
        template=template(style),
        colour=_colour(profile),
        title=title if len(title) <= TITLE_MAX else None,
        handle=f"@{handle}" if handle and len(handle) < HANDLE_MAX else None,
        logo=logo_data,
        font=font,
    )

    await ctx.raise_if_cancelled()
    try:
        await quotas.charge(engine, workspace_id, "renders", get_settings().cap_renders_per_day)
    except AppError as exc:
        if exc.code != quotas.QUOTA_EXCEEDED:
            raise
        raise Fallback("quota_exceeded", exc.code) from None
    try:
        out = await video.render(spec, ctx)  # the JobContext takes progress and cancel (FR-F8)
    except ProviderError as exc:
        raise Fallback("render_failed", exc.code) from None
    await ctx.raise_if_cancelled()
    async with AsyncSession(engine, expire_on_commit=False) as db:
        try:
            return await assets.create_rendered(
                db,
                storage,
                workspace_id,
                brand_id,
                out,
                name=name,
                source=photos[scenes[0].asset_id][0].source,  # the first photo's tier
                script=made,
            )
        except AppError as exc:  # the bytes are not an MP4, or too large
            raise Fallback("output_invalid", exc.code) from None


async def _attach(
    engine: AsyncEngine,
    ctx: JobContext,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    version: int,
    variant_id: uuid.UUID,
    video: Asset,
    flags: list[ReviewFlag],
) -> dict[str, Any]:
    async with AsyncSession(engine) as db:
        post = await _post(db, workspace_id, post_id, version, ctx.job_id, lock=True)
        if post is None:
            await post_generation.discard_video(db, video.id)
            await db.commit()
            return SKIPPED
        variant = next(v for v in post.variants if v.id == variant_id)
        before = variant.asset_id
        variant.asset_id = video.id
        variant.visual_source = video.source
        variant.ai_generated = False
        variant.visual_reason = RENDERED.format(n=len(assets.scene_ids(video)))
        variant.review_flags = [f.model_dump(mode="json") for f in flags]
        post.status = "needs_review"
        post.pending_job_id = None
        await webhooks.enqueue(db, post.id, "post.needs_review")
        old = await db.get(Asset, before) if before is not None else None
        if old is not None and old.id != video.id and assets.is_rendered(old):
            await post_generation.discard_video(db, old.id)  # a reviewer's script replaced it
        await db.commit()
    log.info("video_attached", post_id=str(post_id), asset_id=str(video.id))
    return {"outcome": "rendered", "post_id": str(post_id), "asset_id": str(video.id)}


async def _post(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    version: int,
    job_id: uuid.UUID,
    *,
    lock: bool = False,
) -> Post | None:
    """The post while it still waits for this job: `generating` at `version`, and this job is
    its pending one (a /retry hands the post to a new job)."""
    query = select(Post).where(
        Post.id == post_id,
        Post.workspace_id == workspace_id,
        Post.status == "generating",
        Post.version == version,
        Post.pending_job_id == job_id,
    )
    # of=Post: the joined slot would otherwise make Postgres refuse the lock.
    return await db.scalar(query.with_for_update(of=Post) if lock else query)


def _variant(post: Post) -> PostVariant | None:
    return next((v for v in post.variants if v.platform == post.slot.platform), None)


def _stored(post: Post) -> Select[Asset]:
    """The live videos earlier attempts stored for the post's current version, newest first."""
    return (
        select(Asset)
        .where(
            *_live(post.workspace_id, post.brand_id),
            Asset.type == "video",
            Asset.created_by.is_(None),
            Asset.provider == assets.RENDER_PROVIDER,
            Asset.model == assets.RENDER_MODEL,
            Asset.name == name_for(post.id, post.version),
        )
        .order_by(Asset.created_at.desc(), Asset.id.desc())
    )


def _live(workspace_id: uuid.UUID, brand_id: uuid.UUID) -> tuple[ColumnElement[bool], ...]:
    """A live original of the brand."""
    return (
        Asset.workspace_id == workspace_id,
        Asset.brand_id == brand_id,
        Asset.parent_id.is_(None),
        Asset.deleted_at.is_(None),
    )


def _too_big(photo: Asset) -> bool:
    pixels = (photo.width or 0) * (photo.height or 0)
    return pixels > ffmpeg.MAX_PIXELS or photo.size_bytes > ffmpeg.MAX_INPUT_BYTES


async def _photos(
    db: AsyncSession, workspace_id: uuid.UUID, brand_id: uuid.UUID, script: VideoScript
) -> list[Asset]:
    """The script's photos that still exist, each once."""
    ids = [s.asset_id for s in script.scenes]
    return list(
        await db.scalars(
            select(Asset).where(
                *_live(workspace_id, brand_id), Asset.id.in_(ids), Asset.type == "image"
            )
        )
    )


async def _last_template(db: AsyncSession, post: Post) -> str:
    """The template of the brand's newest video, so a style someone picked stays."""
    script = None
    video = await _newest(
        db,
        post.workspace_id,
        post.brand_id,
        Asset.type == "video",
        Asset.created_by.is_(None),
        Asset.provider == assets.RENDER_PROVIDER,
        Asset.model == assets.RENDER_MODEL,
    )
    if video is not None:
        script = assets.script_of(video)
    return script.template if script is not None else DEFAULT


async def _newest(
    db: AsyncSession, workspace_id: uuid.UUID, brand_id: uuid.UUID, *where: ColumnElement[bool]
) -> Asset | None:
    return await db.scalar(
        select(Asset)
        .where(*_live(workspace_id, brand_id), *where)
        .order_by(Asset.created_at.desc(), Asset.id.desc())
        .limit(1)
    )


async def _font(
    db: AsyncSession, storage: Storage, workspace_id: uuid.UUID, brand_id: uuid.UUID
) -> bytes | None:
    """The brand's newest font the renderer can load."""
    font = await _newest(
        db, workspace_id, brand_id, Asset.type == "font", Asset.ext.in_(["ttf", "otf"])
    )
    data = await _bytes(storage, font) if font is not None else None
    return data if data and await _passes(ffmpeg.check_font, data) else None


async def _bytes(storage: Storage, asset: Asset) -> bytes | None:
    try:
        return await storage.get(asset_key(asset.workspace_id, asset.brand_id, asset.id, asset.ext))
    except ObjectNotFound:
        return None


async def _usable(registry: ProviderRegistry, ctx: JobContext, data: bytes) -> bool:
    """Whether the renderer takes the image and moderation passes it; a moderation outage falls
    back (a retryable one is retried before the final attempt)."""
    if not await _passes(ffmpeg.check_image, data):
        return False
    try:
        result = await registry.moderate(image=data)
    except ProviderError as exc:
        if exc.retryable and ctx.attempt < RENDER_ATTEMPTS:
            raise
        raise Fallback("moderation_unavailable", exc.code) from None
    except AppError as exc:
        raise Fallback("moderation_unavailable", exc.code) from None
    return not result.flagged


async def _scene_gone(engine: AsyncEngine, video: Asset) -> bool:
    ids = assets.scene_ids(video)
    async with AsyncSession(engine) as db:
        live = await db.scalar(
            select(func.count()).where(Asset.id.in_(ids), Asset.deleted_at.is_(None))
        )
    return live != len(ids)


async def _passes(check: Callable[[bytes], None], data: bytes) -> bool:
    """Whether the renderer would take the bytes; Pillow decodes in a thread."""
    try:
        await asyncio.to_thread(check, data)
    except ProviderError:
        return False
    return True


def _code_of(exc: Exception) -> str:
    return exc.code if isinstance(exc, (ProviderError, AppError)) else type(exc).__name__
