"""The review queue (FR-G1..G4): the queue and bulk approve under /v1/workspaces/{workspace_id}, and
approve, reject, regenerate, edit, undo, retry and alternatives of one post under
/v1/posts/{post_id}."""

import uuid
from datetime import datetime
from typing import Annotated, Self

from fastapi import APIRouter, Depends, Query
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

from app.api.deps import Db, authorize
from app.api.posts import Access, PostOut, access, post_outs
from app.api.validation import CONTROL, TEXT_CONTROL, refuse
from app.core.permissions import Permission
from app.domain.accounts import Membership
from app.domain.posts import AlternativeKind
from app.domain.reviews import RejectReason
from app.domain.strategy import Platform
from app.services import alternatives, post_generation, review
from app.services.assets import ALT_MAX
from app.services.post_generation import PLATFORM_RULES
from app.services.review import VariantChange

TEXT_MAX = max(rule.limit for rule in PLATFORM_RULES.values())  # the longest caption

workspace_access = authorize(read=Permission.view, write=Permission.edit)
# The same callable as the router dependency, so FastAPI runs it once.
WorkspaceAccess = Annotated[Membership, Depends(workspace_access)]

router = APIRouter(prefix="/v1/posts", dependencies=[Depends(access)])
workspace_router = APIRouter(prefix="/v1/workspaces", dependencies=[Depends(workspace_access)])


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


def _empty_or_not_blank(value: str) -> str:
    return _not_blank(value) if value else value


def _unique(values: list[str]) -> list[str]:
    if len(set(values)) != len(values):
        raise ValueError("must not repeat")
    return values


Version = Annotated[int, Field(ge=1)]


class ApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: Version


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: Version
    reasons: Annotated[
        list[RejectReason], Field(min_length=1, max_length=5), AfterValidator(_unique)
    ]
    note: Annotated[str, Field(max_length=1000), refuse(TEXT_CONTROL)] | None = None

    @model_validator(mode="after")
    def _other_has_a_note(self) -> Self:
        if "other" in self.reasons and not (self.note or "").strip():
            raise ValueError("a note is required with the reason other")
        return self


class RewriteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: Version
    feedback: Annotated[
        str, Field(max_length=1000), refuse(TEXT_CONTROL), AfterValidator(_not_blank)
    ]


class VariantEditIn(BaseModel):
    """Omitted or null fields stay as they are."""

    model_config = ConfigDict(extra="forbid")

    platform: Platform
    # Caps refuse huge bodies before any normalisation; the platform's own limits come after.
    text: (
        Annotated[str, Field(max_length=TEXT_MAX), refuse(TEXT_CONTROL), AfterValidator(_not_blank)]
        | None
    ) = None
    # Stored without the "#": "#ramen" and "＃ramen" both become "ramen".
    hashtags: (
        Annotated[list[str], Field(max_length=30), AfterValidator(review.stored_hashtags)] | None
    ) = None
    first_comment: (
        Annotated[
            str, Field(max_length=500), refuse(TEXT_CONTROL), AfterValidator(_empty_or_not_blank)
        ]
        | None
    ) = None  # "" clears
    alt_text: (
        Annotated[str, Field(max_length=ALT_MAX), refuse(CONTROL), AfterValidator(_not_blank)]
        | None
    ) = None
    asset_id: uuid.UUID | None = None
    # A carousel's photos after the first, in order (FR-E2); [] leaves one photo.
    slide_ids: (
        Annotated[list[uuid.UUID], Field(max_length=post_generation.MAX_SLIDES - 1)] | None
    ) = None


def _one_per_platform(variants: list[VariantEditIn]) -> list[VariantEditIn]:
    _unique([v.platform for v in variants])
    return variants


class PostEditIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: Version
    starts_at: AwareDatetime | None = None
    variants: Annotated[
        list[VariantEditIn], Field(max_length=4), AfterValidator(_one_per_platform)
    ] = []


class AlternativesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: Platform
    kind: AlternativeKind


class AlternativesJobOut(BaseModel):
    post_id: uuid.UUID
    job_id: uuid.UUID


class AlternativeOut(BaseModel):
    """FR-E6: a caption (text, hashtags, first_comment) or an image (asset_id, alt_text) to edit
    the post with. The ones of one request share its job_id."""

    id: uuid.UUID
    job_id: uuid.UUID
    platform: Platform
    kind: AlternativeKind
    text: str | None
    hashtags: list[str] | None
    first_comment: str | None
    asset_id: uuid.UUID | None
    alt_text: str | None
    ai_generated: bool
    chosen_at: datetime | None
    created_at: datetime


FROM_ASSET = {"alt_text", "ai_generated"}


class AlternativesOut(BaseModel):
    items: list[AlternativeOut]


class BulkApproveEntryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    post_id: uuid.UUID
    base_version: Version


def _one_per_post(entries: list[BulkApproveEntryIn]) -> list[BulkApproveEntryIn]:
    if len({e.post_id for e in entries}) != len(entries):
        raise ValueError("post ids must not repeat")
    return entries


class BulkApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    posts: Annotated[
        list[BulkApproveEntryIn],
        Field(min_length=1, max_length=100),
        AfterValidator(_one_per_post),
    ]


class WaitingOut(BaseModel):
    brand_id: uuid.UUID
    count: int
    timezone: str  # the brand's IANA zone, for the times the review screen shows


class ReviewQueueOut(BaseModel):
    items: list[PostOut]
    next_cursor: uuid.UUID | None
    waiting: list[WaitingOut]  # needs_review posts per brand, whatever the filter and page


class PostReviewOut(BaseModel):
    post: PostOut
    job_id: uuid.UUID | None  # the job the post now waits for (retry: always one)


class SkippedOut(BaseModel):
    post_id: uuid.UUID
    code: str
    message: str


class BulkApproveOut(BaseModel):
    approved: list[uuid.UUID]
    skipped: list[SkippedOut]


@workspace_router.get("/{workspace_id}/review-queue")
async def review_queue(
    workspace_id: uuid.UUID,
    db: Db,
    brand_id: uuid.UUID | None = None,
    # An empty cursor (the first page) means none.
    cursor: Annotated[uuid.UUID | None, BeforeValidator(lambda v: v or None)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ReviewQueueOut:
    posts, next_cursor, waiting = await review.queue(db, workspace_id, brand_id, cursor, limit)
    return ReviewQueueOut(
        items=await post_outs(db, posts),
        next_cursor=next_cursor,
        waiting=[WaitingOut(brand_id=b, count=n, timezone=tz) for b, n, tz in waiting],
    )


@workspace_router.post("/{workspace_id}/posts/approve")
async def bulk_approve(
    workspace_id: uuid.UUID, body: BulkApproveIn, db: Db, member: WorkspaceAccess
) -> BulkApproveOut:
    entries = [(e.post_id, e.base_version) for e in body.posts]
    approved, skipped = await review.approve_many(db, workspace_id, member.user_id, entries)
    return BulkApproveOut(
        approved=approved, skipped=[SkippedOut.model_validate(s) for s in skipped]
    )


@router.post("/{post_id}/approve")
async def approve_post(post_id: uuid.UUID, body: ApproveIn, db: Db, member: Access) -> PostOut:
    post = await review.approve(db, member.workspace_id, member.user_id, post_id, body.base_version)
    (out,) = await post_outs(db, [post])
    return out


@router.post("/{post_id}/reject")
async def reject_post(post_id: uuid.UUID, body: RejectIn, db: Db, member: Access) -> PostOut:
    post = await review.reject(
        db,
        member.workspace_id,
        member.user_id,
        post_id,
        body.base_version,
        list(body.reasons),
        body.note,
    )
    (out,) = await post_outs(db, [post])
    return out


@router.post("/{post_id}/regenerate")
async def regenerate_post(post_id: uuid.UUID, body: RewriteIn, db: Db, member: Access) -> PostOut:
    post = await review.rewrite(
        db, member.workspace_id, member.user_id, post_id, body.base_version, body.feedback
    )
    (out,) = await post_outs(db, [post])
    return out


@router.post("/{post_id}/alternatives", status_code=202)
async def ask_alternatives(
    post_id: uuid.UUID, body: AlternativesIn, db: Db, member: Access
) -> AlternativesJobOut:
    job = await alternatives.request(db, member.workspace_id, post_id, body.platform, body.kind)
    return AlternativesJobOut(post_id=post_id, job_id=job.id)


@router.get("/{post_id}/alternatives")
async def list_alternatives(post_id: uuid.UUID, db: Db, member: Access) -> AlternativesOut:
    rows = await alternatives.offered(db, member.workspace_id, post_id)
    return AlternativesOut(
        items=[
            AlternativeOut(
                **{c: getattr(a, c) for c in AlternativeOut.model_fields if c not in FROM_ASSET},
                alt_text=asset.alt_text if asset is not None else None,
                ai_generated=asset is not None and asset.source == "generated",
            )
            for a, asset in rows
        ]
    )


@router.patch("/{post_id}")
async def edit_post(post_id: uuid.UUID, body: PostEditIn, db: Db, member: Access) -> PostReviewOut:
    post, job = await review.edit(
        db,
        member.workspace_id,
        member.user_id,
        post_id,
        body.base_version,
        body.starts_at,
        [VariantChange(**v.model_dump()) for v in body.variants],
    )
    return PostReviewOut(post=(await post_outs(db, [post]))[0], job_id=job.id if job else None)


@router.post("/{post_id}/undo")
async def undo_post(post_id: uuid.UUID, db: Db, member: Access) -> PostReviewOut:
    post, job = await review.undo(db, member.workspace_id, member.user_id, post_id)
    return PostReviewOut(post=(await post_outs(db, [post]))[0], job_id=job.id if job else None)


@router.post("/{post_id}/retry")
async def retry_post(post_id: uuid.UUID, db: Db, member: Access) -> PostReviewOut:
    post, job = await review.retry(db, member.workspace_id, post_id)
    return PostReviewOut(post=(await post_outs(db, [post]))[0], job_id=job.id)
