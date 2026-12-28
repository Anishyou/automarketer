"""GET and POST /v1/workspaces/{workspace_id}/api-keys, DELETE /v1/api-keys/{api_key_id} (FR-A4).
Signed-in owners and admins only: a key can't list, create or revoke keys."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.api.deps import Db, authorize
from app.api.validation import CONTROL, refuse
from app.core.permissions import Permission
from app.domain.accounts import ApiKey, Membership, Role
from app.services import api_keys

workspace_access = authorize(read=Permission.manage, write=Permission.manage, allow_keys=False)
access = authorize(
    read=Permission.manage, write=Permission.manage, resource=ApiKey, allow_keys=False
)

workspace_router = APIRouter(
    prefix="/v1/workspaces/{workspace_id}/api-keys", dependencies=[Depends(workspace_access)]
)
router = APIRouter(prefix="/v1/api-keys", dependencies=[Depends(access)])


class ApiKeyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
        refuse(CONTROL),
    ]
    role: Literal[Role.admin, Role.editor, Role.viewer]


class ApiKeyOut(BaseModel):
    """Never the key or its hash."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    prefix: str
    role: Role
    created_at: datetime
    last_used_at: datetime | None


class ApiKeyItem(ApiKeyOut):
    created_by: str  # the creator's email


class ApiKeysOut(BaseModel):
    items: list[ApiKeyItem]


class ApiKeyCreatedOut(ApiKeyOut):
    key: str  # shown this once


@workspace_router.get("")
async def list_api_keys(workspace_id: uuid.UUID, db: Db) -> ApiKeysOut:
    keys = await api_keys.list_active(db, workspace_id)
    return ApiKeysOut(
        items=[
            ApiKeyItem(**ApiKeyOut.model_validate(key).model_dump(), created_by=email)
            for key, email in keys
        ]
    )


@workspace_router.post("", status_code=201)
async def create_api_key(
    workspace_id: uuid.UUID,
    body: ApiKeyIn,
    db: Db,
    member: Annotated[Membership, Depends(workspace_access)],
) -> ApiKeyCreatedOut:
    key, secret = await api_keys.create(db, workspace_id, member.user_id, body.name, body.role)
    return ApiKeyCreatedOut(**ApiKeyOut.model_validate(key).model_dump(), key=secret)


@router.delete("/{api_key_id}", status_code=204)
async def revoke_api_key(
    api_key_id: uuid.UUID, db: Db, member: Annotated[Membership, Depends(access)]
) -> None:
    await api_keys.revoke(db, api_key_id, member.user_id)
