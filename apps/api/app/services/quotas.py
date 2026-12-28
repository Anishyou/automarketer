"""Workspace quotas (FR-L3): daily hard caps on posts, video renders and provider requests, charged
only through `charge`, and the monthly budget in USD, checked by `check_budget`. Days and months are
UTC."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.errors import AppError
from app.core.settings import Settings
from app.domain.accounts import Workspace
from app.domain.usage import UsageRecord
from app.services import rate_limit

log = structlog.get_logger()

Kind = Literal["posts", "renders", "requests"]

QUOTA_EXCEEDED = "quota_exceeded"

LABELS: dict[Kind, str] = {
    "posts": "post generations",
    "renders": "video renders",
    "requests": "provider requests",
}


def _key(kind: Kind, workspace_id: UUID) -> str:
    return f"quota:{kind}:{workspace_id}"


async def charge(engine: AsyncEngine, workspace_id: UUID, kind: Kind, limit: int) -> None:
    """Counts one `kind` for the workspace today, committed on its own (never refunded); raises
    429 quota_exceeded once `limit` is reached."""
    async with AsyncSession(engine) as db:
        taken = await rate_limit.take_daily(db, _key(kind, workspace_id), limit)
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


def month_start(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def next_month(now: datetime) -> datetime:
    return month_start(month_start(now) + timedelta(days=32))


async def spent_this_month(db: AsyncSession, workspace_id: UUID) -> Decimal:
    total: Decimal = (
        await db.execute(
            select(func.coalesce(func.sum(UsageRecord.cost_usd), 0)).where(
                UsageRecord.workspace_id == workspace_id,
                UsageRecord.created_at >= month_start(datetime.now(UTC)),
            )
        )
    ).scalar_one()
    return total


async def budget(db: AsyncSession, workspace_id: UUID, cap: Decimal) -> Decimal:
    """The workspace's own monthly budget, never above the instance's `cap`."""
    own = await db.scalar(select(Workspace.monthly_budget_usd).where(Workspace.id == workspace_id))
    return cap if own is None else min(own, cap)


async def check_budget(engine: AsyncEngine, workspace_id: UUID, cap: Decimal) -> None:
    """Raises 429 quota_exceeded once this month's spend has reached the budget. A call's cost is
    known only afterwards, so the calls in flight at that moment can go a little over."""
    async with AsyncSession(engine) as db:
        limit = await budget(db, workspace_id, cap)
        spent = await spent_this_month(db, workspace_id)
    if spent >= limit:
        log.warning(QUOTA_EXCEEDED, workspace_id=str(workspace_id), kind="budget", limit=str(limit))
        resets = next_month(datetime.now(UTC))
        raise AppError(
            QUOTA_EXCEEDED,
            429,
            f"This workspace has reached its monthly budget of ${limit:.2f}."
            f" It resets on {resets.day} {resets:%B}.",
            {"kind": "budget", "limit": float(limit)},
        )


async def usage(db: AsyncSession, workspace_id: UUID, settings: Settings) -> dict[str, Any]:
    """What the workspace used of each limit, for GET …/usage."""
    now = datetime.now(UTC)
    caps: dict[Kind, int] = {
        "posts": settings.cap_posts_per_day,
        "renders": settings.cap_renders_per_day,
        "requests": settings.cap_requests_per_day,
    }
    today = {
        kind: {
            "used": await rate_limit.daily_count(db, _key(kind, workspace_id)),
            "limit": limit,
        }
        for kind, limit in caps.items()
    }
    return {
        "budget": {
            "used_usd": await spent_this_month(db, workspace_id),
            "limit_usd": await budget(db, workspace_id, settings.cap_budget_usd_per_month),
            "max_usd": settings.cap_budget_usd_per_month,
            "resets_at": next_month(now),
        },
        "today": today
        | {"resets_at": now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)},
    }
