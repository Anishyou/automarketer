"""Retention cleanup (NFR-S8): raw crawl pages, finished jobs, soft-deleted assets past their
restore window, expired rate-limit counters and year-old audit events. The worker tick runs it once
per UTC day (`run_daily`); every batch skips rows another purge holds, so workers can purge side by
side."""

import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

import structlog
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, aliased

from app.db.base import Base
from app.domain.accounts import RateLimit
from app.domain.assets import Asset
from app.domain.audit import AuditEvent
from app.domain.jobs import FINISHED, Job
from app.providers.storage.base import Storage
from app.providers.storage.keys import asset_key
from app.services import rate_limit
from app.services.assets import RESTORE_WINDOW
from app.services.brand_intake import crawl

log = structlog.get_logger()

JOB_RETENTION = timedelta(days=30)
RATE_LIMIT_RETENTION = timedelta(days=7)
AUDIT_RETENTION = timedelta(days=365)
ROW_BATCH = 500
ASSET_BATCH = 100  # originals per batch: their row locks are held across the storage calls
DAILY_KEY = "retention:daily"
# Seconds one purge may take, checked between batches and between storage calls: the worker
# runs it in the same tick as the scheduler, which must not wait long (FR-H3).
TICK_BUDGET = 5.0


@dataclass(frozen=True)
class _Pass:
    storage: Storage
    before: datetime  # assets whose bytes failed are touched, so they wait until a later pass
    deadline: float  # time.monotonic()

    def over(self) -> bool:
        return time.monotonic() >= self.deadline


Batch = Callable[[AsyncEngine, _Pass], Awaitable[tuple[int, bool]]]


async def purge(
    engine: AsyncEngine,
    storage: Storage,
    *,
    max_batches: int = 20,
    budget: float = TICK_BUDGET,
    before: datetime | None = None,
) -> tuple[dict[str, int], bool]:
    """Deleted rows per kind, and whether every batched kind ended on a short batch within the
    `budget` seconds. An asset whose bytes failed to delete is logged and touched, so it is tried
    once per pass; the pass covers assets last touched before `before` (default: now)."""
    deadline = time.monotonic() + budget
    counts = dict.fromkeys(("crawl_pages", "jobs", "assets", "rate_limits", "audit_events"), 0)
    async with AsyncSession(engine) as db:
        counts["crawl_pages"] = await crawl.purge_expired_pages(db)
        await db.commit()
        start = before or (await db.execute(select(func.now()))).scalar_one()
    run = _Pass(storage, start, deadline)
    done = True
    batches: dict[str, Batch] = {
        "jobs": _jobs,
        "assets": _assets,
        "rate_limits": _rate_limits,
        "audit_events": _audit_events,
    }
    for kind, batch in batches.items():
        short = False
        for _ in range(max_batches):
            if run.over():
                break
            deleted, short = await batch(engine, run)
            counts[kind] += deleted
            if short:
                break
        done = done and short
    if any(counts.values()):
        log.info("retention_purged", **counts)
    return counts, done


async def run_daily(engine: AsyncEngine, storage: Storage) -> dict[str, int]:
    """One purge per UTC day: the marker is taken only once a purge finished, so a backlog drains
    over successive ticks and an interrupted run resumes on the next one. Assets that failed today
    wait for tomorrow, so they never keep the day from finishing."""
    async with AsyncSession(engine) as db:
        if await rate_limit.daily_count(db, DAILY_KEY) >= 1:
            return {}
        today = (await db.execute(select(rate_limit.utc_day_start()))).scalar_one()
    counts, done = await purge(engine, storage, budget=TICK_BUDGET, before=today)
    if done:
        async with AsyncSession(engine) as db:
            await rate_limit.take_daily(db, DAILY_KEY, 1)
            await db.commit()
    return {f"purged_{kind}": n for kind, n in counts.items()}


async def _jobs(engine: AsyncEngine, run: _Pass) -> tuple[int, bool]:
    async with AsyncSession(engine) as db, db.begin():
        ids = (
            await db.scalars(
                select(Job.id)
                .where(Job.status.in_(FINISHED), Job.updated_at < func.now() - JOB_RETENTION)
                .order_by(Job.id)
                .limit(ROW_BATCH)
                .with_for_update(skip_locked=True)
            )
        ).all()
        if ids:
            await db.execute(delete(Job).where(Job.id.in_(ids)))
    return len(ids), len(ids) < ROW_BATCH


async def _rate_limits(engine: AsyncEngine, run: _Pass) -> tuple[int, bool]:
    return await _older(engine, RateLimit, RateLimit.window_start, RATE_LIMIT_RETENTION)


async def _audit_events(engine: AsyncEngine, run: _Pass) -> tuple[int, bool]:
    return await _older(engine, AuditEvent, AuditEvent.created_at, AUDIT_RETENTION)


async def _older(
    engine: AsyncEngine,
    model: type[Base],
    at: InstrumentedAttribute[datetime],
    keep: timedelta,
) -> tuple[int, bool]:
    async with AsyncSession(engine) as db, db.begin():
        ids = (
            await db.scalars(
                select(model.id)
                .where(at < func.now() - keep)
                .order_by(model.id)
                .limit(ROW_BATCH)
                .with_for_update(skip_locked=True)
            )
        ).all()
        if ids:
            await db.execute(delete(model).where(model.id.in_(ids)))
    return len(ids), len(ids) < ROW_BATCH


async def _assets(engine: AsyncEngine, run: _Pass) -> tuple[int, bool]:
    """Expired originals with all their children, then expired children of other originals.
    A row whose bytes could not be deleted stays for a later pass, and so does its original."""
    expired = Asset.deleted_at < func.now() - RESTORE_WINDOW
    untried = Asset.updated_at < run.before
    original = aliased(Asset)
    async with AsyncSession(engine) as db, db.begin():
        originals = (
            await db.scalars(
                select(Asset)
                .where(Asset.parent_id.is_(None), expired, untried)
                .order_by(Asset.id)
                .limit(ASSET_BATCH)
                .with_for_update(skip_locked=True)
            )
        ).all()
        # Blocking: a child goes before its original, whatever its own deleted_at.
        children = (
            await db.scalars(
                select(Asset)
                .where(Asset.parent_id.in_([o.id for o in originals]))
                .order_by(Asset.id)
                .with_for_update()
            )
        ).all()
        lone = (
            await db.scalars(
                select(Asset)
                .where(
                    Asset.parent_id.is_not(None),
                    expired,
                    untried,
                    ~select(original.id)
                    .where(
                        original.id == Asset.parent_id,
                        original.deleted_at < func.now() - RESTORE_WINDOW,
                    )
                    .exists(),
                )
                .order_by(Asset.id)
                .limit(ASSET_BATCH)
                .with_for_update(skip_locked=True)
            )
        ).all()
        gone, failed = await _delete_bytes(run, [*children, *lone])
        kept = {c.parent_id for c in children if c.id not in gone}
        heads, head_failed = await _delete_bytes(run, [o for o in originals if o.id not in kept])
        failed |= head_failed | {c.parent_id for c in children if c.id in failed and c.parent_id}
        rows = [a.id for a in [*children, *lone] if a.id in gone]
        if rows:
            await db.execute(delete(Asset).where(Asset.id.in_(rows)))
        if heads:
            await db.execute(delete(Asset).where(Asset.id.in_(heads)))
        if failed:
            await db.execute(
                update(Asset).where(Asset.id.in_(failed)).values(updated_at=func.clock_timestamp())
            )
    # A batch the deadline cut short left rows untried, so it is not the last one.
    short = len(originals) < ASSET_BATCH and len(lone) < ASSET_BATCH and not run.over()
    return len(rows) + len(heads), short


async def _delete_bytes(
    run: _Pass, assets: Sequence[Asset]
) -> tuple[set[uuid.UUID], set[uuid.UUID]]:
    """The ids whose bytes are gone, and those that failed (logged without the key or the error
    text). Rows after the deadline are neither, so the next tick takes them first."""
    gone: set[uuid.UUID] = set()
    failed: set[uuid.UUID] = set()
    for a in assets:
        if run.over():
            break
        try:
            await run.storage.delete(asset_key(a.workspace_id, a.brand_id, a.id, a.ext))
        except Exception as exc:
            log.warning("retention_asset_failed", asset_id=str(a.id), error=type(exc).__name__)
            failed.add(a.id)
        else:
            gone.add(a.id)
    return gone, failed
