"""A brand's learnings (FR-I5): what every post and calendar prompt gets of them, and what people
change. app/services/weekly_learnings.py writes them."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain.learnings import LIMIT, Learning
from app.services import brand_profile


async def current(
    db: AsyncSession, workspace_id: uuid.UUID, brand_id: uuid.UUID
) -> Sequence[Learning]:
    """The pinned ones first, then the oldest."""
    found = await db.scalars(
        select(Learning)
        .where(
            Learning.workspace_id == workspace_id,
            Learning.brand_id == brand_id,
            Learning.ended_at.is_(None),
        )
        .order_by(Learning.pinned.desc(), Learning.id)
    )
    return found.all()


async def for_prompt(db: AsyncSession, workspace_id: uuid.UUID, brand_id: uuid.UUID) -> list[str]:
    return [row.text for row in await current(db, workspace_id, brand_id)]


async def removed(db: AsyncSession, workspace_id: uuid.UUID, brand_id: uuid.UUID) -> Sequence[str]:
    """What people removed, the latest first: the weekly job never gives these again."""
    found = await db.scalars(
        select(Learning.text)
        .where(
            Learning.workspace_id == workspace_id,
            Learning.brand_id == brand_id,
            Learning.ended_reason == "removed",
        )
        .order_by(Learning.ended_at.desc(), Learning.id.desc())
    )
    return found.all()


async def _open(db: AsyncSession, workspace_id: uuid.UUID, learning_id: uuid.UUID) -> Learning:
    """A current learning, under its brand's lock, which the weekly job takes too."""
    query = select(Learning).where(
        Learning.id == learning_id, Learning.workspace_id == workspace_id
    )
    row = await db.scalar(query)
    if row is not None:
        await brand_profile._lock_brand(db, workspace_id, row.brand_id)
        row = await db.scalar(query.execution_options(populate_existing=True))
    if row is None or row.ended_at is not None:
        raise AppError("learning_not_found", 404, "Learning not found")
    return row


async def edit(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    learning_id: uuid.UUID,
    text: str | None,
    pinned: bool | None,
) -> Learning:
    row = await _open(db, workspace_id, learning_id)
    if text is not None and text != row.text:
        others = sum(
            len(o.text)
            for o in await current(db, workspace_id, row.brand_id)
            if o.id != learning_id
        )
        if others + len(text) > LIMIT:
            raise AppError(
                "learnings_too_long",
                422,
                f"The learnings may have {LIMIT} characters together. Shorten or remove one.",
            )
        row.text = text
    if pinned is not None:
        row.pinned = pinned
    await db.commit()
    return row


async def remove(
    db: AsyncSession, workspace_id: uuid.UUID, learning_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    row = await _open(db, workspace_id, learning_id)
    row.ended_at, row.ended_reason, row.ended_by = datetime.now(UTC), "removed", user_id
    await db.commit()
