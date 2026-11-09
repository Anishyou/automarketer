"""Workspace lookup, membership and settings: name (FR-A3) and AI images (FR-N2)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain.accounts import AiImages, Membership, Workspace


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


async def update(
    db: AsyncSession, workspace_id: uuid.UUID, *, name: str | None, ai_images: AiImages | None
) -> Workspace:
    """Sets the fields that are not None."""
    workspace = await get(db, workspace_id)
    if name is not None:
        workspace.name = name
    if ai_images is not None:
        workspace.ai_images = ai_images
    await db.commit()
    return workspace
