"""GET and PATCH /v1/workspaces/{workspace_id} (FR-A3)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, StringConstraints

from app.api.deps import Db, authorize
from app.core.permissions import Permission
from app.domain.accounts import Workspace
from app.services import workspaces

router = APIRouter(
    prefix="/v1/workspaces",
    dependencies=[Depends(authorize(read=Permission.view, write=Permission.manage))],
)


class WorkspaceIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str


def _out(workspace: Workspace) -> WorkspaceOut:
    return WorkspaceOut(id=workspace.id, name=workspace.name)


@router.get("/{workspace_id}")
async def get_workspace(workspace_id: uuid.UUID, db: Db) -> WorkspaceOut:
    return _out(await workspaces.get(db, workspace_id))


@router.patch("/{workspace_id}")
async def rename_workspace(workspace_id: uuid.UUID, body: WorkspaceIn, db: Db) -> WorkspaceOut:
    return _out(await workspaces.rename(db, workspace_id, body.name))
