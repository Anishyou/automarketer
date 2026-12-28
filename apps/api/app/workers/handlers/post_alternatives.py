"""The "post_alternatives" job (FR-E6): three other captions or images for a post in review."""

import uuid
from typing import Any

from pydantic import BaseModel

from app.core.settings import get_settings
from app.domain.posts import AlternativeKind
from app.domain.strategy import Platform
from app.providers.registry import ProviderRegistry, build_registry
from app.providers.storage import build_storage
from app.providers.storage.base import Storage
from app.services import alternatives
from app.workers.queue import JobContext


class PostAlternativesPayload(BaseModel):
    post_id: uuid.UUID
    platform: Platform
    kind: AlternativeKind


async def run(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    registry: ProviderRegistry | None = None,
    storage: Storage | None = None,
) -> dict[str, Any]:
    p = PostAlternativesPayload.model_validate(payload)
    engine = ctx.queue.engine
    return await alternatives.make(
        engine,
        registry or build_registry(get_settings(), engine),
        storage or build_storage(get_settings()),
        ctx=ctx,
        post_id=p.post_id,
        platform=p.platform,
        kind=p.kind,
    )
