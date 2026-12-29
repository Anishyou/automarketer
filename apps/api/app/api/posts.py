"""Posts (FR-E1, FR-E2, FR-N2, FR-D4): the generate job under
/v1/calendar-slots/{calendar_slot_id}, one post under /v1/posts/{post_id}, a brand's posts under
/v1/brands/{brand_id}/posts and Write posts at /v1/brands/{brand_id}/posts/generate."""

import uuid
from datetime import datetime
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, BeforeValidator, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.brand_profile import BrandAccess, brand_access
from app.api.deps import Db, authorize
from app.core.permissions import Permission
from app.domain.accounts import Membership
from app.domain.assets import Asset
from app.domain.calendar import CalendarSlot
from app.domain.client_links import PostComment
from app.domain.posts import Post, PostStatus, VisualSource
from app.domain.strategy import Platform
from app.services import assets, client_links, post_generation
from app.services.compliance.gate import ReviewFlag

slot_access = authorize(read=Permission.view, write=Permission.edit, resource=CalendarSlot)
access = authorize(read=Permission.view, write=Permission.edit, resource=Post)
# The same callables as the router dependencies, so FastAPI runs each once.
SlotAccess = Annotated[Membership, Depends(slot_access)]
Access = Annotated[Membership, Depends(access)]

slot_router = APIRouter(prefix="/v1/calendar-slots", dependencies=[Depends(slot_access)])
router = APIRouter(prefix="/v1/posts", dependencies=[Depends(access)])
brand_router = APIRouter(prefix="/v1/brands", dependencies=[Depends(brand_access)])


class PostJobOut(BaseModel):
    slot_id: uuid.UUID
    job_id: uuid.UUID


class WritePostsOut(BaseModel):
    brand_id: uuid.UUID
    queued: int
    over_limit: int  # open slots left without a job for lack of room under the daily cap


class VariantOut(BaseModel):
    id: uuid.UUID
    platform: Platform
    text: str
    hashtags: list[str]
    caption: str  # text and hashtags as published
    alt_text: str
    first_comment: str | None
    link: str | None
    language: str
    visual_source: VisualSource
    asset_id: uuid.UUID | None
    slide_ids: list[uuid.UUID]  # a carousel's photos after `asset_id`, without deleted ones
    ai_generated: bool  # the "AI image" badge (FR-N2)
    visual_reason: str
    review_flags: list[ReviewFlag]
    video: bool  # the asset (deleted or not) is a video (FR-F1)
    poster_asset_id: uuid.UUID | None  # a rendered video's first scene photo


class CommentOut(BaseModel):
    """What a client wrote about the post on their review link (FR-G5)."""

    model_config = ConfigDict(from_attributes=True)

    author: str
    body: str
    created_at: datetime


COMPUTED = {"caption", "slide_ids", "video", "poster_asset_id"}


class PostOut(BaseModel):
    id: uuid.UUID
    brand_id: uuid.UUID
    slot_id: uuid.UUID
    job_id: uuid.UUID | None
    status: PostStatus
    version: int  # approve, reject and edit send it as base_version (FR-G1..G4)
    pending_job_id: uuid.UUID | None  # the review_check or post_regeneration job it waits for
    auto_approve_at: datetime | None  # autopilot approves it then, unless someone decides first
    starts_at: datetime  # the slot's, UTC
    pillar: str
    idea: str  # the slot's idea and why_now: "Why this slot"
    why_now: str
    created_at: datetime
    variants: list[VariantOut]
    comments: list[CommentOut]  # oldest first

    @classmethod
    def of(
        cls, post: Post, found: dict[uuid.UUID, Asset], comments: list[PostComment]
    ) -> "PostOut":
        """`found` holds the variants' assets by id, from `post_outs`."""
        return cls.model_validate(
            {
                "id": post.id,
                "brand_id": post.brand_id,
                "slot_id": post.slot_id,
                "job_id": post.job_id,
                "status": post.status,
                "version": post.version,
                "pending_job_id": post.pending_job_id,
                "auto_approve_at": post.auto_approve_at,
                "starts_at": post.slot.starts_at,
                "pillar": post.slot.pillar,
                "idea": post.slot.idea,
                "why_now": post.slot.why_now,
                "created_at": post.created_at,
                "variants": [
                    {
                        **{c: getattr(v, c) for c in VariantOut.model_fields if c not in COMPUTED},
                        "caption": post_generation.compose(
                            cast(Platform, v.platform), v.text, v.hashtags
                        ),
                        "slide_ids": v.slides,
                        **_video(found.get(v.asset_id) if v.asset_id is not None else None),
                    }
                    for v in post.variants
                ],
                "comments": comments,
            }
        )


def _video(asset: Asset | None) -> dict[str, object]:
    scenes = assets.scene_ids(asset) if asset is not None else []
    return {
        "video": asset is not None and asset.type == "video",
        "poster_asset_id": scenes[0] if scenes else None,
    }


async def post_outs(db: AsyncSession, posts: list[Post]) -> list[PostOut]:
    """The posts with their variants' assets read in one statement after any write, so `video`
    and `poster_asset_id` follow the current `asset_id`."""
    variants = [v for p in posts for v in p.variants]
    ids = {v.asset_id for v in variants if v.asset_id is not None}
    found = (
        {
            a.id: a
            for a in await db.scalars(
                select(Asset).where(Asset.id.in_(ids)).execution_options(populate_existing=True)
            )
        }
        if ids
        else {}
    )
    said = await client_links.comments(db, [p.id for p in posts])
    return [PostOut.of(p, found, said.get(p.id, [])) for p in posts]


class PostPage(BaseModel):
    items: list[PostOut]
    next_cursor: uuid.UUID | None


@slot_router.post("/{calendar_slot_id}/generate", status_code=202)
async def generate_post(calendar_slot_id: uuid.UUID, db: Db, member: SlotAccess) -> PostJobOut:
    job = await post_generation.request(db, member.workspace_id, calendar_slot_id)
    return PostJobOut(slot_id=calendar_slot_id, job_id=job.id)


@brand_router.post("/{brand_id}/posts/generate", status_code=202)
async def write_posts(brand_id: uuid.UUID, db: Db, member: BrandAccess) -> WritePostsOut:
    written = await post_generation.request_all(db, member.workspace_id, brand_id)
    return WritePostsOut(brand_id=brand_id, queued=written.queued, over_limit=written.over_limit)


@router.get("/{post_id}")
async def get_post(post_id: uuid.UUID, db: Db, member: Access) -> PostOut:
    (out,) = await post_outs(db, [await post_generation.get(db, member.workspace_id, post_id)])
    return out


@brand_router.get("/{brand_id}/posts")
async def list_posts(
    brand_id: uuid.UUID,
    db: Db,
    member: BrandAccess,
    status: PostStatus | None = None,
    # An empty cursor (the first page) means none.
    cursor: Annotated[uuid.UUID | None, BeforeValidator(lambda v: v or None)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> PostPage:
    posts, next_cursor = await post_generation.list_for_brand(
        db, member.workspace_id, brand_id, status, cursor, limit
    )
    return PostPage(items=await post_outs(db, posts), next_cursor=next_cursor)
