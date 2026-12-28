"""GET /v1/workspaces/{workspace_id}/audit (FR-A6): owners and admins read what happened."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.api.deps import Db, authorize
from app.core.permissions import Permission
from app.domain.audit import AuditAction
from app.services import audit

router = APIRouter(
    prefix="/v1/workspaces/{workspace_id}/audit",
    dependencies=[Depends(authorize(read=Permission.manage, write=Permission.manage))],
)


class AuditEventOut(BaseModel):
    id: uuid.UUID
    at: datetime
    action: AuditAction
    actor: str | None  # an email; null for what AutoMarketer did itself
    api_key: str | None  # the name of the key that acted for the actor
    details: dict[str, str]


class AuditOut(BaseModel):
    items: list[AuditEventOut]
    next_cursor: uuid.UUID | None


@router.get("")
async def list_audit_events(
    workspace_id: uuid.UUID,
    db: Db,
    cursor: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AuditOut:
    rows, next_cursor = await audit.page(db, workspace_id, cursor, limit)
    return AuditOut(
        items=[
            AuditEventOut.model_validate(
                {
                    "id": event.id,
                    "at": event.created_at,
                    "action": event.action,
                    "actor": email,
                    "api_key": key,
                    "details": event.details,
                }
            )
            for event, email, key in rows
        ],
        next_cursor=next_cursor,
    )
