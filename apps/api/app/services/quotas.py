"""Daily hard caps per workspace (FR-L3): posts, video renders and provider requests per UTC day.
Every cap is charged only through `charge`."""

from typing import Literal
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.errors import AppError
from app.services import rate_limit

log = structlog.get_logger()

Kind = Literal["posts", "renders", "requests"]

QUOTA_EXCEEDED = "quota_exceeded"

LABELS: dict[Kind, str] = {
    "posts": "post generations",
    "renders": "video renders",
    "requests": "provider requests",
}


async def charge(engine: AsyncEngine, workspace_id: UUID, kind: Kind, limit: int) -> None:
    """Counts one `kind` for the workspace today, committed on its own (never refunded); raises
    429 quota_exceeded once `limit` is reached."""
    async with AsyncSession(engine) as db:
        taken = await rate_limit.take_daily(db, f"quota:{kind}:{workspace_id}", limit)
        await db.commit()
    if not taken:
        log.warning(QUOTA_EXCEEDED, workspace_id=str(workspace_id), kind=kind, limit=limit)
        raise AppError(
            QUOTA_EXCEEDED,
            429,
            f"This workspace has reached its daily limit of {limit} {LABELS[kind]}."
            " It resets at 00:00 UTC.",
            {"kind": kind, "limit": limit},
        )
