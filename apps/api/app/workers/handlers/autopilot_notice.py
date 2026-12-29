"""The "autopilot_notice" job (FR-G4): tells a brand's approvers what autopilot will approve."""

import uuid
from typing import Any

from pydantic import BaseModel

from app.core.settings import get_settings
from app.providers.email import build_email
from app.providers.email.base import EmailProvider
from app.services.approval import autopilot
from app.workers.queue import JobContext


class AutopilotNoticePayload(BaseModel):
    brand_id: uuid.UUID
    earlier: autopilot.Announcement | None = None  # written by an attempt that told only some


async def run(
    ctx: JobContext, payload: dict[str, Any], *, email: EmailProvider | None = None
) -> dict[str, Any]:
    p = AutopilotNoticePayload.model_validate(payload)
    return await autopilot.send(
        ctx.queue.engine,
        email or build_email(get_settings()),
        ctx=ctx,
        brand_id=p.brand_id,
        earlier=p.earlier,
    )
