"""The "asset_improve" job (FR-C4): a new version of a photo, edited as the user asked."""

import uuid
from typing import Any

from pydantic import BaseModel

from app.core.settings import get_settings
from app.providers.registry import ProviderRegistry, build_registry
from app.providers.storage import build_storage
from app.providers.storage.base import Storage
from app.services import asset_ai
from app.workers.queue import JobContext


class AssetImprovePayload(BaseModel):
    asset_id: uuid.UUID
    user_id: uuid.UUID
    instruction: str
    area: asset_ai.Area | None = None


async def run(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    registry: ProviderRegistry | None = None,
    storage: Storage | None = None,
) -> dict[str, Any]:
    p = AssetImprovePayload.model_validate(payload)
    engine = ctx.queue.engine
    return await asset_ai.improve(
        engine,
        registry or build_registry(get_settings(), engine),
        storage or build_storage(get_settings()),
        workspace_id=ctx.workspace_id,
        asset_id=p.asset_id,
        user_id=p.user_id,
        instruction=p.instruction,
        area=p.area,
        job_id=ctx.job_id,
        ctx=ctx,
    )
