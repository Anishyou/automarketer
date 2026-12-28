"""One-tap approval links (FR-G7): POST /v1/approval-links/{token} decides or describes the
emailed post, /undo takes the link's decision back. Public: the signed token is the credential,
and every tap is a POST the landing page sends, so a link prefetcher decides nothing."""

import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Body
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.assets import Store
from app.api.deps import Db
from app.domain.strategy import Platform
from app.services.approval.links import tap, undo

router = APIRouter(prefix="/v1/approval-links")


class ApprovalTapIn(BaseModel):
    """`version` is the version the page showed, sent with the action the reader picked."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["approve", "skip"] | None = None
    version: Annotated[int, Field(ge=1, le=2**31 - 1)] | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.version is not None and self.action is None:
            raise ValueError("version needs action")
        return self


class ApprovalBrandOut(BaseModel):
    id: uuid.UUID
    name: str


class ApprovalPhotoOut(BaseModel):
    url: str
    alt: str


class ApprovalPostOut(BaseModel):
    caption: str
    hashtags: list[str]
    starts_at: datetime
    platforms: list[Platform]
    photo_url: str | None
    photo_alt: str | None
    more_photos: list[ApprovalPhotoOut]  # a carousel's photos after `photo_url` (FR-E2)
    video_note: str | None  # "Slideshow video of {n} photos" or "Video" in the photo's place


class ApprovalChangeOut(BaseModel):
    field: Literal["caption", "starts_at", "photo", "other"]
    before: str | None
    after: str | None


class ApprovalLinkOut(BaseModel):
    """What the landing page shows. No ids but the brand's, no email address but `by`."""

    state: Literal[
        "approved", "skipped", "undone", "already_approved", "used", "changed", "open_in_app"
    ]
    reason: Literal["rewriting", "blocked", "past", "failed"] | None
    decision: Literal["approve", "skip"] | None
    at: datetime | None
    by: str | None
    undo_until: datetime | None
    current_version: int
    changes: list[ApprovalChangeOut]
    brand: ApprovalBrandOut
    timezone: str
    post: ApprovalPostOut


@router.post("/{token}")
async def tap_approval_link(
    token: str, db: Db, storage: Store, body: Annotated[ApprovalTapIn | None, Body()] = None
) -> ApprovalLinkOut:
    tapped = body or ApprovalTapIn()
    found = await tap(db, storage, token, tapped.action, tapped.version)
    return ApprovalLinkOut.model_validate(found)


@router.post("/{token}/undo")
async def undo_approval_link(token: str, db: Db, storage: Store) -> ApprovalLinkOut:
    return ApprovalLinkOut.model_validate(await undo(db, storage, token))
