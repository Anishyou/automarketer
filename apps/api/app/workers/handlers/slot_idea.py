"""The "slot_idea" job (FR-D4): a new idea for one calendar slot."""

import uuid
from typing import Any

from pydantic import BaseModel

from app.core.settings import get_settings
from app.providers.registry import ProviderRegistry, build_registry
from app.services.strategy import calendar
from app.workers.queue import JobContext


class SlotIdeaPayload(BaseModel):
    slot_id: uuid.UUID


async def run(
    ctx: JobContext, payload: dict[str, Any], *, registry: ProviderRegistry | None = None
) -> dict[str, Any]:
    p = SlotIdeaPayload.model_validate(payload)
    return await calendar.new_idea(
        ctx.queue.engine,
        registry or build_registry(get_settings(), ctx.queue.engine),
        workspace_id=ctx.workspace_id,
        slot_id=p.slot_id,
        job_id=ctx.job_id,
        ctx=ctx,
    )
