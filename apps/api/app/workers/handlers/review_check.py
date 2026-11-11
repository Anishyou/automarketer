"""The "review_check" job (FR-G2, FR-E5): the brand-safety gate again on a post's edited
variants."""

import uuid
from typing import Any

from pydantic import BaseModel

from app.core.safe_http import SafeHttpClient
from app.core.settings import get_settings
from app.providers.registry import ProviderRegistry, build_registry
from app.providers.storage import build_storage
from app.providers.storage.base import Storage
from app.services import review
from app.workers.queue import JobContext


class PostVersionPayload(BaseModel):
    post_id: uuid.UUID
    version: int  # the post's version when the job was queued; any other makes it skip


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
        return await review.recheck(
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
