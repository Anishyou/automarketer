"""Fixed-window rate limits (NFR-S7), daily counters (FR-L3) and token buckets (FR-H4, NFR-S7)
stored in Postgres."""

import math
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, Integer, case, cast, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain.accounts import RateLimit

# Signed-in requests (NFR-S7): this many at once, then one per interval (5 a second). A busy screen
# polls a job every second and reads a handful of queries.
REQUEST_BUCKET_CAPACITY = 300
REQUEST_BUCKET_INTERVAL = timedelta(milliseconds=200)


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


def utc_day_start() -> ColumnElement[datetime]:
    """The start of today's UTC calendar day on the database clock, whatever the session zone."""
    utc_now = func.timezone("UTC", func.now())
    return func.timezone("UTC", func.date_trunc("day", utc_now))


async def take_daily(db: AsyncSession, key: str, limit: int) -> bool:
    """Counts one use of `key` today unless `limit` is already reached; never commits. The
    conflicting row's lock serialises concurrent callers."""
    day = utc_day_start()
    expired = RateLimit.window_start < day
    stmt = insert(RateLimit).values(key=key, window_start=day, count=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=[RateLimit.key],
        set_={
            "window_start": day,
            "count": case((expired, 1), else_=RateLimit.count + 1),
            "updated_at": func.clock_timestamp(),
        },
        where=expired | (RateLimit.count < limit),
    )
    return (await db.execute(stmt.returning(RateLimit.count))).first() is not None


async def take_bucket(
    db: AsyncSession, key: str, capacity: int, interval: timedelta
) -> timedelta | None:
    """Takes one token from `key`'s bucket (GCRA: `window_start` is the theoretical arrival time,
    `capacity` at once, then one per `interval`); None when taken, else the wait until one is
    free, writing nothing. Never commits; the conflicting row's lock serialises callers."""
    burst = capacity * interval
    new_tat = func.greatest(RateLimit.window_start, func.now()) + interval
    stmt = insert(RateLimit).values(key=key, window_start=func.now() + interval, count=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=[RateLimit.key],
        set_={"window_start": new_tat, "count": 1, "updated_at": func.clock_timestamp()},
        where=new_tat - func.now() <= burst,
    )
    if (await db.execute(stmt.returning(RateLimit.id))).first() is not None:
        return None
    # Refused: the row exists and the upsert locked it, so this reads the value it refused on.
    wait: timedelta | None = await db.scalar(
        select(new_tat - func.now() - burst).where(RateLimit.key == key)
    )
    assert wait is not None
    return wait


async def limit_requests(db: AsyncSession, key: str) -> None:
    """Counts one API request of the credential `key` and commits; 429 `rate_limited` when its
    bucket is empty. Committed now, so the row lock never outlives this check."""
    wait = await take_bucket(
        db, "requests:" + key, REQUEST_BUCKET_CAPACITY, REQUEST_BUCKET_INTERVAL
    )
    await db.commit()
    if wait is not None:
        raise too_many(max(1, math.ceil(wait.total_seconds())), "Too many requests")


async def daily_count(db: AsyncSession, key: str) -> int:
    count = await db.scalar(
        select(RateLimit.count).where(
            RateLimit.key == key, RateLimit.window_start == utc_day_start()
        )
    )
    return count or 0


async def clear(db: AsyncSession, key: str) -> None:
    await db.execute(delete(RateLimit).where(RateLimit.key == key))


def too_many(retry_after: int, message: str = "Too many attempts") -> AppError:
    return AppError("rate_limited", 429, message, headers={"Retry-After": str(retry_after)})
