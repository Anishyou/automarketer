"""The "post_generation" job (FR-E1): the post for one calendar slot."""

import uuid
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel

from app.core.safe_http import SafeHttpClient
from app.core.settings import get_settings
from app.domain.strategy import Platform
from app.providers.publishers import build_publishers
from app.providers.publishers.base import Publisher
from app.providers.registry import ProviderRegistry, build_registry
from app.providers.storage import build_storage
from app.providers.storage.base import Storage
from app.services import post_generation
from app.workers.queue import JobContext


class PostGenerationPayload(BaseModel):
    slot_id: uuid.UUID


async def run(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    registry: ProviderRegistry | None = None,
    storage: Storage | None = None,
    client: SafeHttpClient | None = None,
    publishers: Mapping[Platform, Publisher] | None = None,
) -> dict[str, Any]:
    p = PostGenerationPayload.model_validate(payload)
    storage = storage or build_storage(get_settings())
    if publishers is None:
        publishers = build_publishers(get_settings(), storage)
    http = client or SafeHttpClient()
    try:
        return await post_generation.generate(
            ctx.queue.engine,
            registry or build_registry(get_settings(), ctx.queue.engine),
            storage,
            http,
            workspace_id=ctx.workspace_id,
            slot_id=p.slot_id,
            job_id=ctx.job_id,
            ctx=ctx,
            publishers=publishers,
        )
    finally:
        if client is None:
            await http.aclose()
