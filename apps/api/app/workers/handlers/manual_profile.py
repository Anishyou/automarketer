"""The "manual_profile" job (FR-B7): synthesises the profile of a brand without a website from
what the owner typed into the form."""

import uuid
from typing import Any

from pydantic import BaseModel

from app.core.settings import get_settings
from app.providers.registry import ProviderRegistry, build_registry
from app.services import brand_profile
from app.workers.queue import JobContext


class ManualProfilePayload(BaseModel):
    brand_id: uuid.UUID
    name: str
    description: str
    vertical: str


async def run(
    ctx: JobContext, payload: dict[str, Any], *, registry: ProviderRegistry | None = None
) -> dict[str, Any]:
    p = ManualProfilePayload.model_validate(payload)
    await ctx.raise_if_cancelled()
    profile = await brand_profile.synthesise_manual(
        ctx.queue.engine,
        registry or build_registry(get_settings(), ctx.queue.engine),
        workspace_id=ctx.workspace_id,
        job_id=ctx.job_id,
        **p.model_dump(),
    )
    return {"profile": profile}
