"""Workspace lookup, membership and settings (FR-A3, FR-E1, FR-L3, FR-L4, FR-N2)."""

import uuid
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.errors import AppError
from app.core.permissions import MATRIX, Permission
from app.domain.accounts import Membership, Workspace
from app.domain.jobs import Job, JobStatus
from app.services import post_generation


async def membership(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> tuple[Membership, bool] | None:
    """The membership and whether the workspace is being deleted (FR-L5). Then it counts only for
    the owner, and for nobody once the time to cancel is over."""
    row = (
        await db.execute(
            select(Membership, Workspace.delete_after.is_not(None))
            .join(Workspace, Workspace.id == Membership.workspace_id)
            .where(
                Membership.workspace_id == workspace_id, Membership.user_id == user_id, open_to()
            )
        )
    ).one_or_none()
    return row and (row[0], row[1])


def open_to() -> ColumnElement[bool]:
    """Whether the membership counts now, for a query over Membership and its Workspace."""
    return Workspace.delete_after.is_(None) | (
        (Workspace.delete_after > func.now()) & (Membership.role.in_(MATRIX[Permission.own]))
    )


async def get(db: AsyncSession, workspace_id: uuid.UUID) -> Workspace:
    workspace = await db.get(Workspace, workspace_id)
    if workspace is None:
        raise AppError("workspace_not_found", 404, "Workspace not found")
    return workspace


async def update(db: AsyncSession, workspace_id: uuid.UUID, changes: dict[str, Any]) -> Workspace:
    """Sets the columns in `changes` (validated by the router). Turning auto_write off also cancels
    the tick's queued jobs (keyed `post_generation:`, the key cleared); running jobs and Write posts
    jobs (no key) are kept."""
    if changes.get("auto_write") is False:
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
    for name, value in changes.items():
        setattr(workspace, name, value)
    await db.commit()
    return workspace
