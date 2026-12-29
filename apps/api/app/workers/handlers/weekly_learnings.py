"""The "weekly_learnings" job (FR-I5): what a brand's last weeks of posts taught."""

import uuid
from typing import Any

from pydantic import BaseModel

from app.core.settings import get_settings
from app.providers.registry import ProviderRegistry, build_registry
from app.services import weekly_learnings
from app.workers.queue import JobContext


class WeeklyLearningsPayload(BaseModel):
    brand_id: uuid.UUID


async def run(
    ctx: JobContext, payload: dict[str, Any], *, registry: ProviderRegistry | None = None
) -> dict[str, Any]:
    p = WeeklyLearningsPayload.model_validate(payload)
    return await weekly_learnings.learn(
        ctx.queue.engine,
        registry or build_registry(get_settings(), ctx.queue.engine),
        ctx=ctx,
        brand_id=p.brand_id,
    )
