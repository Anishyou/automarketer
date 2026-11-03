"""GET /v1/jobs/{job_id} and POST /v1/jobs/{job_id}/cancel (FR-K2, FR-K3)."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from app.api.deps import Db, authorize
from app.core.permissions import Permission
from app.domain.accounts import Membership
from app.domain.jobs import Job, JobStatus
from app.services import jobs

access = authorize(read=Permission.view, write=Permission.edit, resource=Job)
# The same callable as the router dependency, so FastAPI runs it once and hands over the result.
Access = Annotated[Membership, Depends(access)]

router = APIRouter(prefix="/v1/jobs", dependencies=[Depends(access)])


class JobOut(BaseModel):
    """Never the payload or the lock columns."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: str
    status: JobStatus
    progress: int
    attempts: int
    max_attempts: int
    cancel_requested: bool
    result: dict[str, Any] | None
    error: dict[str, Any] | None
    run_after: datetime
    created_at: datetime
    updated_at: datetime


@router.get("/{job_id}")
async def get_job(job_id: uuid.UUID, db: Db, member: Access) -> JobOut:
    return JobOut.model_validate(await jobs.get(db, job_id, member.workspace_id))


@router.post("/{job_id}/cancel")
async def cancel_job(job_id: uuid.UUID, db: Db, member: Access) -> JobOut:
    return JobOut.model_validate(await jobs.cancel(db, job_id, member.workspace_id))
