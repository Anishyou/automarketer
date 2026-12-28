"""The "voice_samples" job (FR-N4): one idea in three tones, for the user to pick from."""

import uuid
from typing import Any

from pydantic import BaseModel

from app.core.settings import get_settings
from app.providers.registry import ProviderRegistry, build_registry
from app.services import voice
from app.workers.queue import JobContext


class VoiceSamplesPayload(BaseModel):
    brand_id: uuid.UUID


async def run(
    ctx: JobContext, payload: dict[str, Any], *, registry: ProviderRegistry | None = None
) -> dict[str, Any]:
    p = VoiceSamplesPayload.model_validate(payload)
    engine = ctx.queue.engine
    registry = registry or build_registry(get_settings(), engine)
    return await voice.samples(engine, registry, ctx=ctx, brand_id=p.brand_id)
