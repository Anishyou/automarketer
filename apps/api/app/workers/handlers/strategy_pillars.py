"""The "strategy_pillars" job (FR-D2): content pillars for a brand's proposed strategy."""

import uuid
from typing import Any

from pydantic import BaseModel

from app.core.settings import get_settings
from app.providers.registry import ProviderRegistry, build_registry
from app.services.strategy import strategies
from app.workers.queue import JobContext


class StrategyPillarsPayload(BaseModel):
    brand_id: uuid.UUID


async def run(
    ctx: JobContext, payload: dict[str, Any], *, registry: ProviderRegistry | None = None
) -> dict[str, Any]:
    p = StrategyPillarsPayload.model_validate(payload)
    outcome = await strategies.generate_pillars(
        ctx.queue.engine,
        registry or build_registry(get_settings(), ctx.queue.engine),
        workspace_id=ctx.workspace_id,
        brand_id=p.brand_id,
        job_id=ctx.job_id,
        ctx=ctx,
    )
    return {"outcome": outcome}
