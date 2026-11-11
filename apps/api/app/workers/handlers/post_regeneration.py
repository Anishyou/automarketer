"""The "post_regeneration" job (FR-G3): a new version of a rejected post, in place."""

from typing import Any

from app.core.safe_http import SafeHttpClient
from app.core.settings import get_settings
from app.providers.registry import ProviderRegistry, build_registry
from app.providers.storage import build_storage
from app.providers.storage.base import Storage
from app.services import review
from app.workers.handlers.review_check import PostVersionPayload
from app.workers.queue import JobContext


async def run(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    registry: ProviderRegistry | None = None,
    storage: Storage | None = None,
    client: SafeHttpClient | None = None,
) -> dict[str, Any]:
    p = PostVersionPayload.model_validate(payload)
    http = client or SafeHttpClient()
    try:
        return await review.regenerate(
            ctx.queue.engine,
            registry or build_registry(get_settings(), ctx.queue.engine),
            storage or build_storage(get_settings()),
            http,
            workspace_id=ctx.workspace_id,
            post_id=p.post_id,
            version=p.version,
            job_id=ctx.job_id,
            ctx=ctx,
        )
    finally:
        if client is None:
            await http.aclose()
