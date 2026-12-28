"""The "voice_import" job (FR-N3): a brand's voice from its latest Instagram posts."""

import uuid
from typing import Any

from pydantic import BaseModel

from app.core.security import secret_box
from app.core.settings import get_settings
from app.providers.aggregator import AggregatorClient, build_aggregator
from app.providers.registry import ProviderRegistry, build_registry
from app.services import voice
from app.workers.queue import JobContext


class VoiceImportPayload(BaseModel):
    brand_id: uuid.UUID


async def run(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    registry: ProviderRegistry | None = None,
    aggregator: AggregatorClient | None = None,
) -> dict[str, Any]:
    p = VoiceImportPayload.model_validate(payload)
    settings = get_settings()
    return await voice.learn(
        ctx.queue.engine,
        registry or build_registry(settings, ctx.queue.engine),
        aggregator or build_aggregator(settings),
        secret_box(settings),
        ctx=ctx,
        brand_id=p.brand_id,
    )
