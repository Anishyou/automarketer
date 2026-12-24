"""The "photo_repick" job (FR-N1, FR-N2): the owner's photos into a brand's unapproved drafts."""

import uuid
from typing import Any

from pydantic import BaseModel

from app.services import review
from app.workers.queue import JobContext


class PhotoRepickPayload(BaseModel):
    brand_id: uuid.UUID


async def run(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    p = PhotoRepickPayload.model_validate(payload)
    return await review.repick(ctx.queue.engine, ctx.workspace_id, p.brand_id, ctx)
