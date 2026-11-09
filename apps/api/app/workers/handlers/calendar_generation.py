"""The "calendar_generation" job (FR-D3): a brand's calendar slots for a window."""

import uuid
from datetime import date
from typing import Any

from pydantic import BaseModel

from app.core.settings import get_settings
from app.providers.registry import ProviderRegistry, build_registry
from app.services.strategy import calendar
from app.workers.queue import JobContext


class CalendarGenerationPayload(BaseModel):
    brand_id: uuid.UUID
    starts_on: date
    weeks: int


async def run(
    ctx: JobContext, payload: dict[str, Any], *, registry: ProviderRegistry | None = None
) -> dict[str, Any]:
    p = CalendarGenerationPayload.model_validate(payload)
    return await calendar.generate(
        ctx.queue.engine,
        registry or build_registry(get_settings(), ctx.queue.engine),
        workspace_id=ctx.workspace_id,
        brand_id=p.brand_id,
        job_id=ctx.job_id,
        starts_on=p.starts_on,
        weeks=p.weeks,
        ctx=ctx,
    )
