"""Workspace lookup, membership and settings: name (FR-A3), AI images (FR-N2), automatic post
writing (FR-E1) and the monthly budget (FR-L3)."""

import uuid
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain.accounts import AiImages, Membership, Workspace
from app.domain.jobs import Job, JobStatus
from app.services import post_generation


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
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    name: str | None,
    ai_images: AiImages | None,
    auto_write: bool | None,
    budget: tuple[Decimal | None] | None,
) -> Workspace:
    """Sets the fields that are not None; `budget` holds the new one, None for the instance's
    cap. Turning auto_write off also cancels the tick's queued
    jobs (keyed `post_generation:`, the key cleared); running jobs and Write posts jobs (no key)
    are kept."""
    if auto_write is False:
        # Waits for a tick's workspace transaction, so it cannot queue after the cancel below.
        await db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": post_generation.WRITE_LOCK.format(workspace_id=workspace_id)},
        )
        await db.execute(
            sql_update(Job)
            .where(
                Job.workspace_id == workspace_id,
                Job.type == "post_generation",
                Job.status == JobStatus.queued,
                Job.dedupe_key.startswith("post_generation:", autoescape=True),
            )
            # The key is dropped so the tick can queue the slot again today once it is back on.
            .values(cancel_requested=True, status=JobStatus.cancelled, dedupe_key=None)
        )
    workspace = await get(db, workspace_id)
    if name is not None:
        workspace.name = name
    if ai_images is not None:
        workspace.ai_images = ai_images
    if auto_write is not None:
        workspace.auto_write = auto_write
    if budget is not None:
        workspace.monthly_budget_usd = budget[0]
    await db.commit()
    return workspace
