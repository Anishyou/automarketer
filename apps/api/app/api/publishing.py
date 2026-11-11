"""Publish attempt history (FR-H6) under /v1/posts/{post_id}/attempts."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.assets import Store
from app.api.deps import Db, authorize
from app.core.permissions import Permission
from app.domain.accounts import Membership
from app.domain.posts import Post, PostStatus
from app.domain.publishing import AttemptStatus
from app.domain.strategy import Platform
from app.services import publishing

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
