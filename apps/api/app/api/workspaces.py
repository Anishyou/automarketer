"""GET and PATCH /v1/workspaces/{workspace_id}: the name (FR-A3), AI images (FR-N2), automatic
post writing (FR-E1) and the monthly budget (FR-L3); GET …/usage, what was used of each limit."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Self

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

from app.api.deps import Db, authorize
from app.core.permissions import Permission
from app.core.settings import CAP_MAX, get_settings
from app.domain.accounts import AiImages, Workspace
from app.services import quotas, workspaces

router = APIRouter(
    prefix="/v1/workspaces",
    dependencies=[Depends(authorize(read=Permission.view, write=Permission.manage))],
)


class WorkspaceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
        | None
    ) = None
    ai_images: AiImages | None = None
    auto_write: StrictBool | None = None
    # null: the instance's own cap. A budget above that cap counts as the cap.
    monthly_budget_usd: Annotated[Decimal, Field(ge=1, le=CAP_MAX, decimal_places=2)] | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        values = (self.name, self.ai_images, self.auto_write)
        if all(v is None for v in values) and "monthly_budget_usd" not in self.model_fields_set:
            raise ValueError("send name, ai_images, auto_write or monthly_budget_usd")
        return self


class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str
    ai_images: AiImages
    auto_write: bool
    monthly_budget_usd: float | None


class BudgetOut(BaseModel):
    used_usd: float
    limit_usd: float
    max_usd: float  # the most the workspace may set
    resets_at: datetime


class CapOut(BaseModel):
    used: int
    limit: int


class TodayOut(BaseModel):
    posts: CapOut
    renders: CapOut
    requests: CapOut
    resets_at: datetime


class UsageOut(BaseModel):
    """What the workspace used of each limit; months and days are UTC."""

    budget: BudgetOut
    today: TodayOut


def _out(workspace: Workspace) -> WorkspaceOut:
    return WorkspaceOut.model_validate(
        {
            "id": workspace.id,
            "name": workspace.name,
            "ai_images": workspace.ai_images,
            "auto_write": workspace.auto_write,
            "monthly_budget_usd": workspace.monthly_budget_usd,
        }
    )


@router.get("/{workspace_id}")
async def get_workspace(workspace_id: uuid.UUID, db: Db) -> WorkspaceOut:
    return _out(await workspaces.get(db, workspace_id))


@router.patch("/{workspace_id}")
async def update_workspace(workspace_id: uuid.UUID, body: WorkspaceIn, db: Db) -> WorkspaceOut:
    workspace = await workspaces.update(
        db,
        workspace_id,
        name=body.name,
        ai_images=body.ai_images,
        auto_write=body.auto_write,
        budget=(
            (body.monthly_budget_usd,) if "monthly_budget_usd" in body.model_fields_set else None
        ),
    )
    return _out(workspace)


@router.get("/{workspace_id}/usage")
async def get_usage(workspace_id: uuid.UUID, db: Db) -> UsageOut:
    return UsageOut.model_validate(await quotas.usage(db, workspace_id, get_settings()))
