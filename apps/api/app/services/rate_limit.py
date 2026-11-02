"""Fixed-window rate limits stored in Postgres (NFR-S7)."""

from datetime import timedelta

from sqlalchemy import Integer, case, cast, delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain.accounts import RateLimit


async def hit(db: AsyncSession, key: str, window_seconds: int) -> tuple[int, int]:
    """Counts one hit on `key` and commits; returns (count in this window, seconds left)."""
    expired = RateLimit.window_start + timedelta(seconds=window_seconds) <= func.now()
    stmt = insert(RateLimit).values(key=key, window_start=func.now(), count=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=[RateLimit.key],
        set_={
            "window_start": case((expired, func.now()), else_=RateLimit.window_start),
            "count": case((expired, 1), else_=RateLimit.count + 1),
            "updated_at": func.clock_timestamp(),
        },
    )
    seconds_left = func.extract("epoch", RateLimit.window_start - func.now()) + window_seconds
    row = (
        await db.execute(
            stmt.returning(
                RateLimit.count, cast(func.greatest(1, func.ceil(seconds_left)), Integer)
            )
        )
    ).one()
    # Committed now, so the count survives the request failing afterwards.
    await db.commit()
    return row[0], row[1]


async def clear(db: AsyncSession, key: str) -> None:
    await db.execute(delete(RateLimit).where(RateLimit.key == key))


def too_many(retry_after: int) -> AppError:
    return AppError(
        "rate_limited", 429, "Too many attempts", headers={"Retry-After": str(retry_after)}
    )
