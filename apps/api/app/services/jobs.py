"""Job status and cancel (FR-K2, FR-K3). Always filtered by (id, workspace_id)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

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
