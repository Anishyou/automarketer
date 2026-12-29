"""FR-E6: three other captions or images for a post in review. The `post_alternatives` job makes
them; choosing one is an ordinary edit (review.edit), which marks it. The others stay for A/B tests
(FR-I4)."""

import uuid
from datetime import datetime
from typing import Any, cast

import structlog
from pydantic import BaseModel, ConfigDict, Field, create_model
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.errors import AppError
from app.domain.accounts import Workspace
from app.domain.assets import Asset
from app.domain.brands import Brand, BrandProfile
from app.domain.jobs import Job, JobStatus
from app.domain.posts import AlternativeKind, Post, PostAlternative, PostVariant
from app.domain.strategy import Platform, StrategyFields
from app.providers.image.base import PromptSpec
from app.providers.registry import ProviderRegistry, serving
from app.providers.storage.base import Storage
from app.services import (
    assets,
    brand_profile,
    image_generation,
    learnings,
    post_generation,
    voice,
)
from app.services.strategy import calendar
from app.services.strategy.verticals import guide_for
from app.workers.queue import JobContext, JobQueue

log = structlog.get_logger()

TYPE = "post_alternatives"
COUNT = 3
SHOWN_BEFORE = 9  # the most earlier captions the model is told not to repeat

CAPTIONS_SYSTEM = (
    f"{post_generation.POST_SYSTEM} The data has current, the post as it is now, and may have "
    f"earlier, other versions of it. Write {COUNT} other versions of the same post: the same idea "
    "and facts, but each with its own hook and its own angle, so that a reader could tell them "
    "apart at once. None may repeat the hook of current, of earlier or of one another."
)


def captions_model(platform: Platform) -> type[BaseModel]:
    option = post_generation.sized(platform, post_generation.CaptionCopy)
    return create_model(
        "PostAlternatives",
        __config__=ConfigDict(extra="forbid"),
        options=(list[option], Field(min_length=COUNT, max_length=COUNT)),  # type: ignore[valid-type]
    )


async def request(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    platform: Platform,
    kind: AlternativeKind,
) -> Job:
    """The queued or running job for the same, else a new one. The post stays as it is."""
    # The row lock makes two quick clicks share one job.
    post = await db.scalar(
        select(Post)
        .where(Post.id == post_id, Post.workspace_id == workspace_id)
        .with_for_update(of=Post)
    )
    if post is None:
        raise AppError("post_not_found", 404, "Post not found")
    if post.status != "needs_review":
        raise AppError(
            "post_not_in_review",
            409,
            "This post is no longer waiting for review.",
            {"status": post.status},
        )
    if platform not in {v.platform for v in post.variants}:
        raise AppError("variant_not_found", 422, f"This post has no {platform} version.")
    payload = {"post_id": str(post_id), "platform": platform, "kind": kind}
    pending: Job | None = await db.scalar(
        select(Job)
        .where(
            Job.workspace_id == workspace_id,
            Job.type == TYPE,
            Job.status.in_([JobStatus.queued, JobStatus.running]),
            Job.cancel_requested.is_(False),
            Job.payload == payload,
        )
        .limit(1)
    )
    if pending is not None:
        return pending
    job = await JobQueue.enqueue(
        db,
        workspace_id=workspace_id,
        type=TYPE,
        payload=payload,
        max_attempts=1,  # someone is waiting: a failure goes straight to their Try again
    )
    await db.commit()
    return job


async def offered(
    db: AsyncSession, workspace_id: uuid.UUID, post_id: uuid.UUID
) -> list[tuple[PostAlternative, Asset | None]]:
    """The post's alternatives, newest first, without the images that were deleted."""
    rows = await db.execute(
        select(PostAlternative, Asset)
        .outerjoin(Asset, Asset.id == PostAlternative.asset_id)
        .where(
            PostAlternative.post_id == post_id,
            PostAlternative.workspace_id == workspace_id,
            Asset.deleted_at.is_(None),
        )
        .order_by(PostAlternative.id.desc())
    )
    return [(a, asset) for a, asset in rows]


async def mark_chosen(db: AsyncSession, variant: PostVariant, at: datetime) -> None:
    """After an edit: the alternatives the variant now shows."""
    await db.flush()
    await db.execute(
        update(PostAlternative)
        .where(
            PostAlternative.post_id == variant.post_id,
            PostAlternative.platform == variant.platform,
            PostAlternative.chosen_at.is_(None),
            (
                (PostAlternative.kind == "caption")
                & (PostAlternative.text == variant.text)
                & (PostAlternative.hashtags == variant.hashtags)
            )
            | ((PostAlternative.kind == "image") & (PostAlternative.asset_id == variant.asset_id)),
        )
        .values(chosen_at=at)
    )


async def make(
    engine: AsyncEngine,
    registry: ProviderRegistry,
    storage: Storage,
    *,
    ctx: JobContext,
    post_id: uuid.UUID,
    platform: Platform,
    kind: AlternativeKind,
) -> dict[str, Any]:
    """The `post_alternatives` job."""
    async with AsyncSession(engine, expire_on_commit=False) as db:
        post = await db.scalar(
            select(Post).where(Post.id == post_id, Post.workspace_id == ctx.workspace_id)
        )
        if post is None or post.status != "needs_review":
            return {"outcome": "skipped"}
        variant = next(v for v in post.variants if v.platform == platform)
        earlier = [a for a, _ in await offered(db, ctx.workspace_id, post_id)]
    with serving(post.slot_id):
        rows = (
            await _captions(engine, registry, ctx, post, variant, earlier)
            if kind == "caption"
            else await _images(engine, registry, storage, ctx, post, variant, earlier)
        )
    await ctx.raise_if_cancelled()
    async with AsyncSession(engine) as db:
        db.add_all(
            [
                PostAlternative(
                    workspace_id=ctx.workspace_id,
                    post_id=post_id,
                    platform=platform,
                    kind=kind,
                    job_id=ctx.job_id,
                    **row,
                )
                for row in rows
            ]
        )
        await db.commit()
    log.info("alternatives_made", post_id=str(post_id), kind=kind, count=len(rows))
    return {"outcome": "made" if rows else "none", "count": len(rows)}


async def _captions(
    engine: AsyncEngine,
    registry: ProviderRegistry,
    ctx: JobContext,
    post: Post,
    variant: PostVariant,
    earlier: list[PostAlternative],
) -> list[dict[str, Any]]:
    platform = cast(Platform, variant.platform)
    async with AsyncSession(engine) as db:
        strategy = await calendar._saved_strategy(db, ctx.workspace_id, post.brand_id)
        fields = StrategyFields.model_validate(strategy.fields)
        profile = BrandProfile.model_validate(
            (await brand_profile.get(db, ctx.workspace_id, post.brand_id)).fields
        )
        timezone = await db.scalar(select(Brand.timezone).where(Brand.id == post.brand_id))
        banned = await post_generation._banned_words(db, ctx.workspace_id)
        brand_voice = await voice.for_prompt(db, ctx.workspace_id, post.brand_id)
        learned = await learnings.for_prompt(db, ctx.workspace_id, post.brand_id)
    texts = [a.text for a in earlier if a.kind == "caption" and a.platform == platform and a.text]
    found = await registry.structured(
        captions_model(platform),
        workspace_id=ctx.workspace_id,
        job_id=ctx.job_id,
        system=CAPTIONS_SYSTEM,
        prompt=post_generation.build_post_prompt(
            profile,
            guide_for(profile.industry.value.vertical),
            fields,
            post.slot,
            calendar.zone(timezone or "UTC"),
            banned_words=banned,
            brand_voice=brand_voice,
            learned=learned,
            extra={"current": variant.text, "earlier": texts[:SHOWN_BEFORE]},
        ),
    )
    rows = []
    for option in cast(Any, found).options:
        text, hashtags, first_comment = post_generation.words(platform, profile, option)
        rows.append({"text": text, "hashtags": hashtags, "first_comment": first_comment})
    if len({variant.text, *(r["text"] for r in rows)}) <= COUNT:
        raise AppError("provider_invalid_output", 502, "The text provider repeated a caption.")
    return rows


async def _images(
    engine: AsyncEngine,
    registry: ProviderRegistry,
    storage: Storage,
    ctx: JobContext,
    post: Post,
    variant: PostVariant,
    earlier: list[PostAlternative],
) -> list[dict[str, Any]]:
    """The brand's next real photos the post doesn't show, topped up with AI images when the
    workspace allows them, or uses them as a fallback and there is no such photo (FR-N2)."""
    async with AsyncSession(engine, expire_on_commit=False) as db:
        shown = {uuid.UUID(i) for i in variant.slides}
        current = await db.get(Asset, variant.asset_id) if variant.asset_id is not None else None
        if current is not None:
            shown |= {current.parent_id or current.id, *assets.scene_ids(current)}
        shown |= {
            a.asset_id for a in earlier if a.asset_id is not None and a.platform == variant.platform
        }
        photos = await post_generation._real_photos(
            db, ctx.workspace_id, post.brand_id, shown, COUNT
        )
        rows = [{"asset_id": p.id} for p in photos]
        ai_images = await db.scalar(
            select(Workspace.ai_images).where(Workspace.id == ctx.workspace_id)
        )
        missing = COUNT - len(rows)
        if missing == 0 or ai_images == "never" or (ai_images == "fallback_only" and rows):
            return rows
        profile = BrandProfile.model_validate(
            (await brand_profile.get(db, ctx.workspace_id, post.brand_id)).fields
        )
        guide = guide_for(profile.industry.value.vertical)
        views = await image_generation.generate(
            db,
            storage,
            registry,
            workspace_id=ctx.workspace_id,
            brand_id=post.brand_id,
            specs=[
                PromptSpec(
                    subject=post.slot.idea[:300],
                    style=", ".join(profile.tone.value.words)[:200],
                    colours=profile.colours.value[:6],
                    must=guide.must,
                    avoid=guide.avoid,
                    aspect=post_generation.PLATFORM_RULES[cast(Platform, variant.platform)].aspect,
                    n=missing,
                )
            ],
            job_id=ctx.job_id,
        )
    return rows + [{"asset_id": v.asset.id} for v in views]
