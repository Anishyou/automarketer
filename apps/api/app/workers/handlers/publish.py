"""The "publish" job (FR-H3, NFR-R2): one claimed post, enqueued by the scheduler tick."""

import uuid
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel

from app.core.settings import get_settings
from app.domain.strategy import Platform
from app.providers.publishers import build_publishers
from app.providers.publishers.base import Publisher
from app.providers.storage import build_storage
from app.providers.storage.base import Storage
from app.services import publishing
from app.workers.queue import JobContext


class PublishPayload(BaseModel):
    post_id: uuid.UUID


async def run(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    publishers: Mapping[Platform, Publisher] | None = None,
    storage: Storage | None = None,
) -> dict[str, Any]:
    p = PublishPayload.model_validate(payload)
    settings = get_settings()
    storage = storage or build_storage(settings)
    if publishers is None:
        publishers = build_publishers(settings, storage)
    return await publishing.publish_post(
        ctx.queue.engine, publishers, ctx=ctx, post_id=p.post_id, storage=storage
    )
