"""Job status and cancel (FR-K2, FR-K3), always filtered by (id, workspace_id), and the
cross-workspace queue counts behind /metrics (FR-K4)."""

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.core.errors import AppError
from app.domain.jobs import FINISHED, Job, JobStatus


async def get(db: AsyncSession, job_id: uuid.UUID, workspace_id: uuid.UUID) -> Job:
    return await _load(db, job_id, workspace_id, lock=False)


async def cancel(db: AsyncSession, job_id: uuid.UUID, workspace_id: uuid.UUID) -> Job:
    """A queued job is cancelled at once; a running one gets the flag its handler checks."""
    # Locked so a concurrent claim can't turn it running between the check and the write.
    job = await _load(db, job_id, workspace_id, lock=True)
    if job.status in FINISHED:
        raise AppError("job_not_cancellable", 409, "This job has already finished.")
    job.cancel_requested = True
    if job.status is JobStatus.queued:
        job.status = JobStatus.cancelled
    await db.commit()
    await db.refresh(job)  # updated_at is set by the database
    return job


async def _load(db: AsyncSession, job_id: uuid.UUID, workspace_id: uuid.UUID, *, lock: bool) -> Job:
    query = select(Job).where(Job.id == job_id, Job.workspace_id == workspace_id)
    if lock:
        query = query.with_for_update()
    # populate_existing: the worker changes rows outside this session.
    job = await db.scalar(query.execution_options(populate_existing=True))
    if job is None:
        raise AppError("job_not_found", 404, "Job not found")
    return job


@dataclass(frozen=True)
class QueueStats:
    jobs: dict[tuple[str, str], int]  # (type, status) -> rows
    queue_depth: dict[str, int]  # type -> queued jobs that are due
    queue_oldest_age_seconds: float  # 0 when none is due


async def queue_stats(conn: AsyncConnection) -> QueueStats:
    """Counts across all workspaces; the result carries no workspace, user or job ids."""
    # shortcut: a full GROUP BY on jobs per scrape; pre-aggregate when the table gets large.
    by_status = await conn.execute(
        select(Job.type, Job.status, func.count()).group_by(Job.type, Job.status)
    )
    due = await conn.execute(
        select(Job.type, func.count(), func.extract("epoch", func.now() - func.min(Job.run_after)))
        .where(Job.status == JobStatus.queued, Job.run_after <= func.now())
        .group_by(Job.type)
    )
    due_rows = due.all()
    return QueueStats(
        jobs={(job_type, str(status)): n for job_type, status, n in by_status},
        queue_depth={job_type: n for job_type, n, _ in due_rows},
        queue_oldest_age_seconds=max((float(age) for _, _, age in due_rows), default=0.0),
    )


async def oldest_queued_age_seconds(conn: AsyncConnection) -> float:
    """queue_stats' queue_oldest_age_seconds as one aggregate, for /ready (NFR-O4)."""
    age = await conn.scalar(
        select(func.extract("epoch", func.now() - func.min(Job.run_after))).where(
            Job.status == JobStatus.queued, Job.run_after <= func.now()
        )
    )
    return 0.0 if age is None else float(age)
