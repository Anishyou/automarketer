"""Workspace lookup, membership and rename (FR-A3)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain.accounts import Membership, Workspace


async def membership(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> Membership | None:
    return await db.scalar(
        select(Membership).where(
            Membership.workspace_id == workspace_id, Membership.user_id == user_id
        )
    )


async def get(db: AsyncSession, workspace_id: uuid.UUID) -> Workspace:
    workspace = await db.get(Workspace, workspace_id)
    if workspace is None:
        raise AppError("workspace_not_found", 404, "Workspace not found")
    return workspace


async def rename(db: AsyncSession, workspace_id: uuid.UUID, name: str) -> Workspace:
    workspace = await get(db, workspace_id)
    workspace.name = name
    await db.commit()
    return workspace
