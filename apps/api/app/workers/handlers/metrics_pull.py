"""The "metrics_pull" job (FR-I1, NFR-R1): one horizon of one live publish attempt, queued by
analytics.schedule when the variant went live."""

import uuid
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel

from app.core.settings import get_settings
from app.domain.analytics import Horizon
from app.domain.strategy import Platform
from app.providers.publishers import build_publishers
from app.providers.publishers.base import Publisher
from app.providers.storage import build_storage
from app.providers.storage.base import Storage
from app.services import analytics
from app.workers.queue import JobContext


class MetricsPullPayload(BaseModel):
    publish_attempt_id: uuid.UUID
    horizon: Horizon


async def run(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    publishers: Mapping[Platform, Publisher] | None = None,
    storage: Storage | None = None,
) -> dict[str, Any]:
    p = MetricsPullPayload.model_validate(payload)
    if publishers is None:
        settings = get_settings()
        publishers = build_publishers(settings, storage or build_storage(settings))
    return await analytics.pull(
        ctx.queue.engine, publishers, ctx=ctx, attempt_id=p.publish_attempt_id, horizon=p.horizon
    )
