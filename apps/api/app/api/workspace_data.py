"""A workspace's data (FR-L5): GET and POST /v1/workspaces/{workspace_id}/export, and POST and
DELETE …/deletion. Only the owner, signed in; all of it works while a deletion is planned."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.api.deps import Db, authorize
from app.core.permissions import Permission
from app.domain.accounts import Membership
from app.providers.storage.base import Storage
from app.services import workspace_deletion, workspace_export

access = authorize(read=Permission.own, write=Permission.own, allow_keys=False, while_deleting=True)
router = APIRouter(prefix="/v1/workspaces/{workspace_id}", dependencies=[Depends(access)])

Owner = Annotated[Membership, Depends(access)]


class ExportFile(BaseModel):
    status: Literal["preparing", "ready", "failed"]
    requested_at: datetime
    expires_at: datetime | None  # when it is ready: until when it can be downloaded
    url: str | None  # works for 15 minutes; read this again for a fresh one


class ExportOut(BaseModel):
    export: ExportFile | None  # the latest one, null without one or after a week


class DeletionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(max_length=200)]  # the workspace's, to confirm


class DeletionOut(BaseModel):
    delete_after: datetime


async def _export(request: Request, db: Db, workspace_id: uuid.UUID) -> ExportOut:
    storage: Storage = request.app.state.storage
    found = await workspace_export.view(db, storage, workspace_id)
    return ExportOut.model_validate({"export": found and vars(found)})


@router.get("/export")
async def get_export(workspace_id: uuid.UUID, request: Request, db: Db) -> ExportOut:
    return await _export(request, db, workspace_id)


@router.post("/export", status_code=202)
async def create_export(
    workspace_id: uuid.UUID, request: Request, member: Owner, db: Db
) -> ExportOut:
    await workspace_export.request(db, workspace_id, member.user_id)
    return await _export(request, db, workspace_id)


@router.post("/deletion")
async def plan_deletion(
    workspace_id: uuid.UUID, body: DeletionIn, member: Owner, db: Db
) -> DeletionOut:
    at = await workspace_deletion.plan(db, workspace_id, member.user_id, body.name)
    return DeletionOut(delete_after=at)


@router.delete("/deletion", status_code=204)
async def cancel_deletion(workspace_id: uuid.UUID, member: Owner, db: Db) -> None:
    await workspace_deletion.cancel(db, workspace_id, member.user_id)
