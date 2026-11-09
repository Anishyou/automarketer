"""A brand's content calendar (FR-D3) under /v1/brands/{brand_id}/calendar, and the job that
generates it."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.brand_profile import BrandAccess, brand_access
from app.api.deps import Db
from app.domain.strategy import Platform
from app.services.strategy import calendar
from app.services.strategy.calendar import Format

router = APIRouter(prefix="/v1/brands", dependencies=[Depends(brand_access)])


class GenerateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weeks: int = Field(default=4, ge=1, le=8)
    starts_on: date | None = None  # a local date; tomorrow in the brand's time zone when None


class CalendarJobOut(BaseModel):
    brand_id: uuid.UUID
    job_id: uuid.UUID


class CitesOut(BaseModel):
    kind: Literal["holiday", "offer", "season"]
    label: str


class SlotOut(BaseModel):
    id: uuid.UUID
    platform: Platform
    starts_at: datetime  # UTC
    pillar: str
    format: Format
    idea: str
    why_now: str
    cites: CitesOut


class CalendarOut(BaseModel):
    brand_id: uuid.UUID
    timezone: str
    slots: list[SlotOut]


@router.post("/{brand_id}/calendar/generate", status_code=202)
async def generate_calendar(
    brand_id: uuid.UUID, body: GenerateIn, db: Db, member: BrandAccess
) -> CalendarJobOut:
    job = await calendar.request(
        db, member.workspace_id, brand_id, weeks=body.weeks, starts_on=body.starts_on
    )
    return CalendarJobOut(brand_id=brand_id, job_id=job.id)


@router.get("/{brand_id}/calendar")
async def get_calendar(
    brand_id: uuid.UUID,
    db: Db,
    member: BrandAccess,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> CalendarOut:
    timezone, rows = await calendar.list_slots(db, member.workspace_id, brand_id, from_, to)
    slots = [
        SlotOut.model_validate(
            {
                "id": r.id,
                "platform": r.platform,
                "starts_at": r.starts_at,
                "pillar": r.pillar,
                "format": r.format,
                "idea": r.idea,
                "why_now": r.why_now,
                "cites": {"kind": r.cites_kind, "label": r.cites_label},
            }
        )
        for r in rows
    ]
    return CalendarOut(brand_id=brand_id, timezone=timezone, slots=slots)
