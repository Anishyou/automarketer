"""Retention cleanup (NFR-S8): raw crawl pages, finished jobs, soft-deleted assets past their
restore window and expired rate-limit counters. The worker tick runs it once per UTC day
(`run_daily`); every batch skips rows another purge holds, so workers can purge side by side."""

import uuid
from collections.abc import Awaitable, Callable, Sequence
from datetime import timedelta

import structlog
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import aliased

from app.domain.accounts import RateLimit
from app.domain.assets import Asset
from app.domain.jobs import FINISHED, Job
from app.providers.storage.base import Storage
from app.providers.storage.keys import asset_key
from app.services import rate_limit
from app.services.assets import RESTORE_WINDOW
from app.services.brand_intake import crawl

log = structlog.get_logger()

JOB_RETENTION = timedelta(days=30)
RATE_LIMIT_RETENTION = timedelta(days=7)
ROW_BATCH = 500
ASSET_BATCH = 100  # originals per batch: their row locks are held across the storage calls
DAILY_KEY = "retention:daily"

Batch = Callable[[AsyncEngine, Storage], Awaitable[tuple[int, bool]]]


async def purge(
    engine: AsyncEngine, storage: Storage, *, max_batches: int = 20
) -> tuple[dict[str, int], bool]:
    """Deleted rows per kind, and whether every batched kind ended on a short batch."""
    counts = dict.fromkeys(("crawl_pages", "jobs", "assets", "rate_limits"), 0)
    async with AsyncSession(engine) as db:
        counts["crawl_pages"] = await crawl.purge_expired_pages(db)
        await db.commit()
    done = True
    batches: dict[str, Batch] = {"jobs": _jobs, "assets": _assets, "rate_limits": _rate_limits}
    for kind, batch in batches.items():
        for _ in range(max_batches):
            deleted, short = await batch(engine, storage)
            counts[kind] += deleted
            if short:
                break
        else:
            done = False
    if any(counts.values()):
        log.info("retention_purged", **counts)
    return counts, done


async def run_daily(engine: AsyncEngine, storage: Storage) -> dict[str, int]:
    """One purge per UTC day: the marker is taken only once a purge finished, so a backlog drains
    over successive ticks and an interrupted run resumes on the next one."""
    async with AsyncSession(engine) as db:
        if await rate_limit.daily_count(db, DAILY_KEY) >= 1:
            return {}
    counts, done = await purge(engine, storage)
    if done:
        async with AsyncSession(engine) as db:
            await rate_limit.take_daily(db, DAILY_KEY, 1)
            await db.commit()
    return {f"purged_{kind}": n for kind, n in counts.items()}


async def _jobs(engine: AsyncEngine, storage: Storage) -> tuple[int, bool]:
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


async def _rate_limits(engine: AsyncEngine, storage: Storage) -> tuple[int, bool]:
    async with AsyncSession(engine) as db, db.begin():
        ids = (
            await db.scalars(
                select(RateLimit.id)
                .where(RateLimit.window_start < func.now() - RATE_LIMIT_RETENTION)
                .order_by(RateLimit.id)
                .limit(ROW_BATCH)
                .with_for_update(skip_locked=True)
            )
        ).all()
        if ids:
            await db.execute(delete(RateLimit).where(RateLimit.id.in_(ids)))
    return len(ids), len(ids) < ROW_BATCH


async def _assets(engine: AsyncEngine, storage: Storage) -> tuple[int, bool]:
    """Expired originals with all their children, then expired children of other originals.
    A row whose bytes could not be deleted stays for the next run, and so does its original."""
    expired = Asset.deleted_at < func.now() - RESTORE_WINDOW
    original = aliased(Asset)
    async with AsyncSession(engine) as db, db.begin():
        originals = (
            await db.scalars(
                select(Asset)
                .where(Asset.parent_id.is_(None), expired)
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
        gone = await _delete_bytes(storage, [*children, *lone])
        failed = {c.parent_id for c in children if c.id not in gone}
        gone |= await _delete_bytes(storage, [o for o in originals if o.id not in failed])
        rows = [a for a in [*children, *lone] if a.id in gone]
        if rows:
            await db.execute(delete(Asset).where(Asset.id.in_([a.id for a in rows])))
        heads = [o.id for o in originals if o.id in gone]
        if heads:
            await db.execute(delete(Asset).where(Asset.id.in_(heads)))
    short = len(originals) < ASSET_BATCH and len(lone) < ASSET_BATCH
    return len(rows) + len(heads), short


async def _delete_bytes(storage: Storage, assets: Sequence[Asset]) -> set[uuid.UUID]:
    """The ids whose bytes are gone; a failure is logged without the key or the error text."""
    gone: set[uuid.UUID] = set()
    for a in assets:
        try:
            await storage.delete(asset_key(a.workspace_id, a.brand_id, a.id, a.ext))
        except Exception as exc:
            log.warning("retention_asset_failed", asset_id=str(a.id), error=type(exc).__name__)
        else:
            gone.add(a.id)
    return gone
