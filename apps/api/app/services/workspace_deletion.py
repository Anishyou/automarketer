"""Deleting a workspace (FR-L5, NFR-C4): the owner plans it, everything stops, and `GRACE` later
the worker's tick deletes it for good. Until then the owner can cancel."""

import time
import uuid
from datetime import datetime, timedelta

import structlog
from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import AppError
from app.core.security import SecretBox, SecretUnreadable
from app.domain.accounts import Membership, User, Workspace
from app.domain.assets import Asset
from app.domain.calendar import CalendarSlot
from app.domain.jobs import Job, JobStatus
from app.domain.posts import Post
from app.domain.publishing import PublishAttempt
from app.domain.social_accounts import AggregatorProfile, read_profile_key
from app.providers.aggregator import AggregatorClient, AggregatorError
from app.providers.storage.base import Storage
from app.providers.storage.keys import asset_key, workspace_export_key
from app.services import audit, workspace_export
from app.services.publishing import MAYBE_LIVE

log = structlog.get_logger()

GRACE = timedelta(days=7)
# How long an unreachable partner holds up a deletion that is due; then the profile stays there.
PARTNER_PATIENCE = timedelta(days=1)
TICK_BUDGET = 5.0  # seconds, checked between batches and calls: the tick also publishes
BATCH = 100
MISSED = (
    "Its time passed while this workspace was going to be deleted."
    " Publish it now if it should still go out."
)


async def plan(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, name: str
) -> datetime:
    """When it will be gone. `name` must be the workspace's, typed to confirm; asking again keeps
    the first date."""
    workspace = await _locked(db, workspace_id)
    if name.strip() != workspace.name:
        raise AppError("name_mismatch", 422, "Type the workspace's name exactly as it is.")
    if workspace.delete_after is None:
        now = (await db.execute(select(func.now()))).scalar_one()
        workspace.delete_after = now + GRACE
        audit.record(db, workspace_id, "workspace.deletion_planned", user_id)
        log.info("workspace_deletion_planned", workspace_id=str(workspace_id))
    due = workspace.delete_after
    await db.commit()
    return due


async def cancel(db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Everything goes on as before, except that posts whose time passed meanwhile end as failed
    instead of all going out at once."""
    workspace = await _locked(db, workspace_id)
    if workspace.delete_after is None:
        return
    workspace.delete_after = None
    missed = select(CalendarSlot.id).where(
        CalendarSlot.id == Post.slot_id, CalendarSlot.starts_at <= func.now()
    )
    # A post already handed to its publish job, unless part of it is or may be live: that goes on.
    waiting = select(Job.id).where(Job.id == Post.publish_job_id, Job.status == JobStatus.queued)
    live = select(PublishAttempt.id).where(
        PublishAttempt.post_id == Post.id,
        PublishAttempt.status.in_(MAYBE_LIVE),
    )
    await db.execute(
        update(Post)
        .where(
            Post.workspace_id == workspace_id,
            ((Post.status == "approved") & missed.exists())
            | ((Post.status == "scheduled") & (Post.publish_at <= func.now()))
            | ((Post.status == "publishing") & waiting.exists() & ~live.exists()),
        )
        .values(status="failed", failure_reason=MISSED)
        .execution_options(synchronize_session=False)
    )
    audit.record(db, workspace_id, "workspace.deletion_cancelled", user_id)
    await db.commit()
    log.info("workspace_deletion_cancelled", workspace_id=str(workspace_id))


async def _locked(db: AsyncSession, workspace_id: uuid.UUID) -> Workspace:
    """The workspace, unless its time to cancel ended while the request waited for the lock."""
    workspace = await db.scalar(
        select(Workspace)
        .where(Workspace.id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    # Read after the wait, on the clock that moves: now() is when the request's transaction began.
    now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    if workspace is None or (workspace.delete_after is not None and workspace.delete_after <= now):
        raise AppError("workspace_not_found", 404, "Workspace not found")
    return workspace


async def run_due(
    engine: AsyncEngine,
    storage: Storage,
    aggregator: AggregatorClient,
    box: SecretBox,
    *,
    budget: float = TICK_BUDGET,
) -> int:
    """The tick's deletions: stored files first, then the partner's profiles, then the rows, so
    nothing is left that no row names. What the budget or an error cuts short goes on at the next
    tick. Returns the workspaces deleted."""
    deadline = time.monotonic() + budget
    async with AsyncSession(engine) as db:
        due = list(
            await db.scalars(
                select(Workspace.id)
                .where(Workspace.delete_after <= func.now())
                # In any order, so one that keeps failing slowly is not always ahead of the rest.
                .order_by(func.random())
            )
        )
    count = 0
    for workspace_id in due:
        if time.monotonic() >= deadline:
            break
        try:
            count += await _delete(engine, storage, aggregator, box, workspace_id, deadline)
        except Exception as exc:  # one workspace's storage trouble must not hold up the others
            log.warning(
                "workspace_deletion_failed",
                workspace_id=str(workspace_id),
                error=type(exc).__name__,
            )
    return count


async def _delete(
    engine: AsyncEngine,
    storage: Storage,
    aggregator: AggregatorClient,
    box: SecretBox,
    workspace_id: uuid.UUID,
    deadline: float,
) -> bool:
    while True:
        async with AsyncSession(engine) as db, db.begin():
            workspace = await db.scalar(
                select(Workspace)
                .where(Workspace.id == workspace_id, Workspace.delete_after <= func.now())
                # key_share: a click on a published short link, which names the workspace, never
                # waits for the storage or the partner.
                .with_for_update(skip_locked=True, key_share=True)
            )
            if workspace is None:  # another worker has it
                return False
            # A job that is still running could store a file after its row is gone.
            running = select(Job.id).where(
                Job.workspace_id == workspace_id,
                Job.status == JobStatus.running,
                Job.locked_until > func.now(),
            )
            if await db.scalar(select(running.exists())):
                return False
            if not await _files(db, storage, workspace_id) and not await _profile(
                db, aggregator, box, workspace
            ):
                await _rows(db, workspace_id)
                break
        if time.monotonic() >= deadline:
            return False
    log.info("workspace_deleted", workspace_id=str(workspace_id))
    return True


async def _files(db: AsyncSession, storage: Storage, workspace_id: uuid.UUID) -> bool:
    """Deletes one batch of files and forgets them; False once there are none."""
    # An original's children go first: they name it.
    child = aliased(Asset)
    assets = list(
        await db.scalars(
            select(Asset)
            .where(
                Asset.workspace_id == workspace_id,
                Asset.parent_id.is_not(None) | ~exists().where(child.parent_id == Asset.id),
            )
            .order_by(Asset.id)
            .limit(BATCH)
        )
    )
    if assets:
        for a in assets:
            await storage.delete(asset_key(a.workspace_id, a.brand_id, a.id, a.ext))
        await db.execute(delete(Asset).where(Asset.id.in_([a.id for a in assets])))
        return True
    attempts = (
        await db.execute(
            select(PublishAttempt.id, PublishAttempt.export_key)
            .where(
                PublishAttempt.workspace_id == workspace_id, PublishAttempt.export_key.is_not(None)
            )
            .order_by(PublishAttempt.id)
            .limit(BATCH)
        )
    ).all()
    if attempts:
        for _, key in attempts:
            assert key is not None
            await storage.delete(key)
        await db.execute(
            update(PublishAttempt)
            .where(PublishAttempt.id.in_([i for i, _ in attempts]))
            .values(export_key=None)
        )
        return True
    exports = list(
        await db.scalars(
            select(Job.id).where(
                Job.workspace_id == workspace_id, Job.type == workspace_export.TYPE
            )
        )
    )
    for export_id in exports:
        await storage.delete(workspace_export_key(workspace_id, export_id))
    await db.execute(delete(Job).where(Job.id.in_(exports)))
    return bool(exports)


async def _profile(
    db: AsyncSession, aggregator: AggregatorClient, box: SecretBox, workspace: Workspace
) -> bool:
    """Deletes one brand's profile at the publishing partner, which disconnects its accounts;
    False once there are none. An unreachable partner is tried again for PARTNER_PATIENCE."""
    profile = await db.scalar(
        select(AggregatorProfile)
        .where(AggregatorProfile.workspace_id == workspace.id)
        .order_by(AggregatorProfile.id)
        .limit(1)
    )
    if profile is None:
        return False
    assert workspace.delete_after is not None
    now = (await db.execute(select(func.now()))).scalar_one()
    try:
        await aggregator.delete_profile(
            read_profile_key(box, profile.profile_key, profile.brand_id)
        )
    except (AggregatorError, SecretUnreadable) as exc:
        patient = now < workspace.delete_after + PARTNER_PATIENCE
        if isinstance(exc, AggregatorError) and exc.retryable and patient:
            raise
        log.error("partner_profile_left", brand_id=str(profile.brand_id), error=type(exc).__name__)
    await db.delete(profile)
    await db.flush()
    return True


async def _rows(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    """The workspace with every row that belongs to it, and the accounts of members who are in no
    other workspace."""
    members = list(
        await db.scalars(
            select(User.id)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.workspace_id == workspace_id)
            .order_by(User.id)
            .with_for_update(of=User)  # an invite they accept elsewhere meanwhile is seen below
        )
    )
    await db.execute(delete(Workspace).where(Workspace.id == workspace_id))
    await db.execute(
        delete(User).where(User.id.in_(members), ~exists().where(Membership.user_id == User.id))
    )
