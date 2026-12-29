"""A brand's learnings (FR-I5): /v1/brands/{brand_id}/learnings and /v1/learnings/{learning_id}."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.assets import Store
from app.api.brand_profile import BrandAccess, brand_access
from app.api.deps import Db, authorize
from app.api.validation import CONTROL, refuse
from app.core.permissions import Permission
from app.domain.accounts import Membership
from app.domain.learnings import TEXT_MAX, EndReason, Learning
from app.domain.strategy import Platform
from app.services import learnings, weekly_learnings
from app.services.weekly_learnings import Metric

access = authorize(read=Permission.view, write=Permission.edit, resource=Learning)
Access = Annotated[Membership, Depends(access)]

brand_router = APIRouter(
    prefix="/v1/brands/{brand_id}/learnings", dependencies=[Depends(brand_access)]
)
router = APIRouter(prefix="/v1/learnings", dependencies=[Depends(access)])


class LearningPostOut(BaseModel):
    post_id: uuid.UUID
    platform: Platform
    metric: Metric | None
    value: int | None = Field(description="The metric when the learning was written, a count.")
    image_url: str | None = Field(description="A signed thumbnail that works for 15 minutes.")
    alt_text: str


class LearningOut(BaseModel):
    id: uuid.UUID
    text: str
    evidence: str = Field(description="What it is based on.")
    pinned: bool = Field(description="Pinned ones stay when the weekly update runs.")
    since: datetime
    posts: list[LearningPostOut]


class EarlierLearningOut(BaseModel):
    id: uuid.UUID
    text: str
    from_: datetime = Field(alias="from")
    to: datetime
    reason: EndReason = Field(description="Replaced by the weekly update, or removed by someone.")
    removed_by: str | None = Field(description="Their email; null once their account is gone.")


class LearningsOut(BaseModel):
    brand_id: uuid.UUID
    timezone: str
    updated_at: datetime | None = Field(description="The last weekly update; null before one.")
    next_update_at: datetime
    limit: int = Field(description="How many characters the current learnings may have together.")
    items: list[LearningOut]
    history: list[EarlierLearningOut] = Field(description="The latest ended ones first.")


class LearningIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, min_length=1, max_length=TEXT_MAX),
            refuse(CONTROL),
        ]
        | None
    ) = None
    pinned: bool | None = None


class LearningEditedOut(BaseModel):
    id: uuid.UUID
    text: str
    pinned: bool


@brand_router.get("")
async def list_learnings(
    brand_id: uuid.UUID, db: Db, storage: Store, member: BrandAccess
) -> LearningsOut:
    body = await weekly_learnings.show(db, storage, member.workspace_id, brand_id)
    return LearningsOut.model_validate(body)


@router.patch("/{learning_id}")
async def edit_learning(
    learning_id: uuid.UUID, body: LearningIn, db: Db, member: Access
) -> LearningEditedOut:
    row = await learnings.edit(db, member.workspace_id, learning_id, body.text, body.pinned)
    return LearningEditedOut(id=row.id, text=row.text, pinned=row.pinned)


@router.delete("/{learning_id}", status_code=204)
async def remove_learning(learning_id: uuid.UUID, db: Db, member: Access) -> None:
    await learnings.remove(db, member.workspace_id, learning_id, member.user_id)
