"""GET and PATCH /v1/workspaces/{workspace_id}: the name (FR-A3) and AI images (FR-N2)."""

import uuid
from typing import Annotated, Self

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.api.deps import Db, authorize
from app.core.permissions import Permission
from app.domain.accounts import AiImages, Workspace
from app.services import workspaces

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

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if self.name is None and self.ai_images is None:
            raise ValueError("send name or ai_images")
        return self


class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str
    ai_images: AiImages


def _out(workspace: Workspace) -> WorkspaceOut:
    return WorkspaceOut.model_validate(
        {"id": workspace.id, "name": workspace.name, "ai_images": workspace.ai_images}
    )


@router.get("/{workspace_id}")
async def get_workspace(workspace_id: uuid.UUID, db: Db) -> WorkspaceOut:
    return _out(await workspaces.get(db, workspace_id))


@router.patch("/{workspace_id}")
async def update_workspace(workspace_id: uuid.UUID, body: WorkspaceIn, db: Db) -> WorkspaceOut:
    workspace = await workspaces.update(db, workspace_id, name=body.name, ai_images=body.ai_images)
    return _out(workspace)
