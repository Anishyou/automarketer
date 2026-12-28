"""Generated images (FR-E3): every spec runs concurrently under the registry's slots (NFR-P5);
the set is stored only when every call succeeded."""

import asyncio
import uuid

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain.brands import Brand
from app.providers.image.base import PromptSpec
from app.providers.registry import ProviderRegistry
from app.providers.storage.base import Storage
from app.services import asset_media, assets
from app.services.assets import AssetView

log = structlog.get_logger()

MAX_SPECS = 5  # at most 20 images per call (D15)


async def generate(
    db: AsyncSession,
    storage: Storage,
    registry: ProviderRegistry,
    *,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    specs: list[PromptSpec],
    job_id: uuid.UUID | None = None,
) -> list[AssetView]:
    """One asset set per image, in spec order then image order; nothing is stored on a failure."""
    if not 1 <= len(specs) <= MAX_SPECS:
        raise AppError("invalid_request", 422, f"Ask for 1 to {MAX_SPECS} images at a time.")
    brand = await db.scalar(
        select(Brand.id).where(Brand.id == brand_id, Brand.workspace_id == workspace_id)
    )
    if brand is None:
        raise AppError("brand_not_found", 404, "Brand not found")
    try:
        async with asyncio.TaskGroup() as tg:
            tasks = [
                tg.create_task(registry.images(s, workspace_id=workspace_id, job_id=job_id))
                for s in specs
            ]
    except ExceptionGroup as group:  # the first failure cancelled the other calls
        raise group.exceptions[0] from None
    views: list[AssetView] = []
    for spec, task in zip(specs, tasks, strict=True):
        batch = task.result()
        for image in batch.images:
            views.append(
                await assets.create_generated(
                    db,
                    storage,
                    workspace_id,
                    brand_id,
                    image.data,
                    name=asset_media.clean_name(spec.subject),
                    prompt_used=batch.prompt,
                    provider=batch.provider,
                    model=batch.model,
                    seed=image.seed,
                    alt_text=spec.subject[: assets.ALT_MAX],
                )
            )
    log.info(
        "images_generated",
        workspace_id=str(workspace_id),
        brand_id=str(brand_id),
        count=len(views),
        provider=batch.provider,
        model=batch.model,
    )
    return views
