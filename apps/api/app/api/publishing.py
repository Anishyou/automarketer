"""Publish attempt history, publish now and unpublish (FR-H6) under /v1/posts/{post_id}/…"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel, ConfigDict

from app.api.assets import Store
from app.api.deps import Db, authorize
from app.api.social_accounts import Aggregator, AppSettings
from app.core.permissions import Permission
from app.domain.accounts import Membership
from app.domain.posts import Post, PostStatus
from app.domain.publishing import AttemptStatus
from app.domain.strategy import Platform
from app.providers.publishers import build_publishers
from app.services import publish_now, publishing, unpublish

access = authorize(read=Permission.view, write=Permission.edit, resource=Post)
# The same callable as the router dependency, so FastAPI runs it once.
Access = Annotated[Membership, Depends(access)]

router = APIRouter(prefix="/v1/posts", dependencies=[Depends(access)])


class AttemptError(BaseModel):
    code: str
    message: str


class AttemptOut(BaseModel):
    id: uuid.UUID
    platform: Platform
    attempt_no: int
    round: int
    status: AttemptStatus
    idempotency_key: str
    remote_id: str | None
    url: str | None
    export_url: str | None  # a signed download link for an export ZIP
    error: AttemptError | None
    started_at: datetime
    finished_at: datetime | None
    unpublished_at: datetime | None  # removed from the platform (the attempt stays succeeded)
    unpublishable: bool  # live, and the partner can remove it now


class AttemptsOut(BaseModel):
    status: PostStatus
    scheduled_for: datetime  # the slot's starts_at
    publish_at: datetime | None
    published_at: datetime | None
    failure_reason: str | None
    items: list[AttemptOut]


# AttemptOut fields copied as stored; never export_key (only its signed URL leaves the API).
COLUMNS = (
    "id",
    "platform",
    "attempt_no",
    "round",
    "status",
    "idempotency_key",
    "remote_id",
    "url",
    "finished_at",
    "unpublished_at",
)


@router.get("/{post_id}/attempts")
async def list_attempts(post_id: uuid.UUID, db: Db, member: Access, storage: Store) -> AttemptsOut:
    post, attempts = await publishing.history(db, member.workspace_id, post_id)
    succeeded = [a for a in attempts if a.status == "succeeded"]
    done = post.status in ("published", "exported") and succeeded
    items = [
        {
            **{c: getattr(a, c) for c in COLUMNS},
            "export_url": await storage.signed_url(a.export_key) if a.export_key else None,
            "error": {"code": a.error_code, "message": a.error_message} if a.error_code else None,
            "started_at": a.created_at,
            "unpublishable": unpublish.unpublishable(a),
        }
        for a in attempts
    ]
    return AttemptsOut.model_validate(
        {
            "status": post.status,
            "scheduled_for": post.slot.starts_at,
            "publish_at": post.publish_at,
            "published_at": succeeded[-1].finished_at if done else None,
            "failure_reason": post.failure_reason,
            "items": items,
        }
    )


class PublishNowIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm_unknown: bool = False  # send again although a platform's outcome is unknown


class PublishNowOut(BaseModel):
    status: PostStatus
    publish_at: datetime | None


@router.post("/{post_id}/publish-now")
async def publish_post_now(
    post_id: uuid.UUID,
    db: Db,
    member: Access,
    body: Annotated[PublishNowIn | None, Body()] = None,
) -> PublishNowOut:
    confirm = body.confirm_unknown if body is not None else False
    post = await publish_now.publish_now(db, member.workspace_id, post_id, confirm, member.user_id)
    return PublishNowOut.model_validate(post, from_attributes=True)


class UnpublishIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: Platform


class UnpublishOut(BaseModel):
    platform: Platform
    unpublished_at: datetime


@router.post("/{post_id}/unpublish")
async def unpublish_post(
    post_id: uuid.UUID,
    body: UnpublishIn,
    db: Db,
    member: Access,
    storage: Store,
    settings: AppSettings,
    aggregator: Aggregator,
) -> UnpublishOut:
    at = await unpublish.unpublish(
        db,
        build_publishers(settings, storage, aggregator),
        workspace_id=member.workspace_id,
        post_id=post_id,
        platform=body.platform,
        user_id=member.user_id,
    )
    return UnpublishOut(platform=body.platform, unpublished_at=at)
