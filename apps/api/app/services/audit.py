"""The audit log (FR-A6): `record` in the transaction of the action, and the paginated read."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.accounts import ApiKey, User
from app.domain.audit import AuditAction, AuditEvent

# The session.info entry holding the API key a request came with (set by app.api.deps.caller).
API_KEY = "api_key_id"


def record(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    action: AuditAction,
    actor_id: uuid.UUID | None,
    *,
    by_caller: bool = True,
    **details: str,
) -> None:
    """Adds the event without a commit, so it is stored exactly when the action is.
    `by_caller=False`: the request only found out about it, so its API key is not named."""
    db.add(
        AuditEvent(
            workspace_id=workspace_id,
            action=action,
            actor_id=actor_id,
            api_key_id=db.info.get(API_KEY) if by_caller else None,
            details=details,
        )
    )


async def page(
    db: AsyncSession, workspace_id: uuid.UUID, cursor: uuid.UUID | None, limit: int
) -> tuple[list[tuple[AuditEvent, str | None, str | None]], uuid.UUID | None]:
    """(event, the actor's email, the API key's name) newest first, and the next cursor."""
    query = (
        select(AuditEvent, User.email, ApiKey.name)
        .outerjoin(User, User.id == AuditEvent.actor_id)
        .outerjoin(ApiKey, ApiKey.id == AuditEvent.api_key_id)
        .where(AuditEvent.workspace_id == workspace_id)
        .order_by(AuditEvent.id.desc())
        .limit(limit + 1)
    )
    if cursor is not None:
        query = query.where(AuditEvent.id < cursor)
    rows: list[tuple[AuditEvent, str | None, str | None]] = [
        (event, email, key) for event, email, key in await db.execute(query)
    ]
    more = len(rows) > limit
    rows = rows[:limit]
    return rows, rows[-1][0].id if more else None
