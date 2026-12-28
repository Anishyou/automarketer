"""A brand's content calendar (FR-D3) under /v1/brands/{brand_id}/calendar, the job that
generates it, and slot editing (FR-D4): add a slot there, move, re-idea or remove one under
/v1/calendar-slots/{calendar_slot_id}."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool

from app.api.brand_profile import BrandAccess, brand_access
from app.api.deps import Db, authorize
from app.api.validation import CONTROL_CHARS
from app.core.permissions import Permission
from app.domain.accounts import Membership
from app.domain.calendar import CalendarSlot
from app.domain.posts import PostStatus
from app.domain.strategy import Platform
from app.services.strategy import calendar
from app.services.strategy.calendar import Format

slot_access = authorize(read=Permission.view, write=Permission.edit, resource=CalendarSlot)
# The same callable as the router dependency, so FastAPI runs it once.
SlotAccess = Annotated[Membership, Depends(slot_access)]

router = APIRouter(prefix="/v1/brands", dependencies=[Depends(brand_access)])
slot_router = APIRouter(prefix="/v1/calendar-slots", dependencies=[Depends(slot_access)])


class GenerateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # calendar.default_weeks when None
    weeks: int | None = Field(default=None, ge=1, le=8)
    starts_on: date | None = None  # a local date; tomorrow in the brand's time zone when None


class CalendarJobOut(BaseModel):
    brand_id: uuid.UUID
    job_id: uuid.UUID
    weeks: int  # what the job plans; a job already waiting keeps its own


class CitesOut(BaseModel):
    kind: Literal["holiday", "offer", "weather", "season"]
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
    post_id: uuid.UUID | None  # a slot with a post moves with its post, in review
    post_status: PostStatus | None  # null without a post

    @classmethod
    def of(
        cls, r: CalendarSlot, post_id: uuid.UUID | None = None, post_status: str | None = None
    ) -> "SlotOut":
        return cls.model_validate(
            {
                "id": r.id,
                "platform": r.platform,
                "starts_at": r.starts_at,
                "pillar": r.pillar,
                "format": r.format,
                "idea": r.idea,
                "why_now": r.why_now,
                "cites": {"kind": r.cites_kind, "label": r.cites_label},
                "post_id": post_id,
                "post_status": post_status,
            }
        )


class CalendarOut(BaseModel):
    brand_id: uuid.UUID
    timezone: str
    # While in the future, no post is written automatically: the brand waits for its owner photos.
    drafts_held_until: datetime | None
    default_weeks: int  # what a generate without weeks plans now
    slots: list[SlotOut]


class SlotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: Platform
    starts_at: AwareDatetime
    pillar: str = Field(pattern=rf"^[^{CONTROL_CHARS}]{{1,40}}$")
    # 1 to 120 characters (the SlotIdea limit), not all whitespace.
    idea: str = Field(
        max_length=120, pattern=rf"^[^{CONTROL_CHARS}]*[^\s{CONTROL_CHARS}][^{CONTROL_CHARS}]*$"
    )
    format: Format


class SlotEditIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    starts_at: AwareDatetime | None = None
    regenerate_idea: StrictBool = False


class SlotEditOut(BaseModel):
    slot: SlotOut
    job_id: uuid.UUID | None  # the slot_idea job, queued or reused


@router.post("/{brand_id}/calendar/generate", status_code=202)
async def generate_calendar(
    brand_id: uuid.UUID, body: GenerateIn, db: Db, member: BrandAccess
) -> CalendarJobOut:
    job = await calendar.request(
        db, member.workspace_id, brand_id, weeks=body.weeks, starts_on=body.starts_on
    )
    return CalendarJobOut(brand_id=brand_id, job_id=job.id, weeks=job.payload["weeks"])


@router.get("/{brand_id}/calendar")
async def get_calendar(
    brand_id: uuid.UUID,
    db: Db,
    member: BrandAccess,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> CalendarOut:
    timezone, held, rows = await calendar.list_slots(db, member.workspace_id, brand_id, from_, to)
    return CalendarOut(
        brand_id=brand_id,
        timezone=timezone,
        drafts_held_until=held,
        default_weeks=calendar.default_weeks(held),
        slots=[SlotOut.of(*r) for r in rows],
    )


@router.post("/{brand_id}/calendar/slots", status_code=201)
async def add_slot(brand_id: uuid.UUID, body: SlotIn, db: Db, member: BrandAccess) -> SlotOut:
    slot = await calendar.add_slot(db, member.workspace_id, brand_id, **body.model_dump())
    return SlotOut.of(slot)


@slot_router.patch("/{calendar_slot_id}")
async def edit_slot(
    calendar_slot_id: uuid.UUID, body: SlotEditIn, db: Db, member: SlotAccess
) -> SlotEditOut:
    slot, job = await calendar.edit_slot(
        db,
        member.workspace_id,
        calendar_slot_id,
        starts_at=body.starts_at,
        regenerate_idea=body.regenerate_idea,
    )
    return SlotEditOut(slot=SlotOut.of(slot), job_id=job.id if job else None)


@slot_router.delete("/{calendar_slot_id}", status_code=204, response_class=Response)
async def delete_slot(calendar_slot_id: uuid.UUID, db: Db, member: SlotAccess) -> None:
    await calendar.delete_slot(db, member.workspace_id, calendar_slot_id)
