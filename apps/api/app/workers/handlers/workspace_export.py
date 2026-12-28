"""The "workspace_export" job (FR-L5): the ZIP and the email that it is ready; and
"workspace_export_cleanup", which deletes the ZIP a week later."""

import uuid
from typing import Any

from pydantic import BaseModel

from app.core.settings import get_settings
from app.providers.email import build_email
from app.providers.email.base import EmailProvider
from app.providers.storage import build_storage
from app.providers.storage.base import Storage
from app.services import workspace_export
from app.workers.queue import JobContext


class ExportPayload(BaseModel):
    user_id: uuid.UUID


class CleanupPayload(BaseModel):
    export_id: uuid.UUID


async def run(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    storage: Storage | None = None,
    email: EmailProvider | None = None,
) -> dict[str, Any]:
    p = ExportPayload.model_validate(payload)
    settings = get_settings()
    return await workspace_export.run(
        ctx.queue.engine,
        storage or build_storage(settings),
        email or build_email(settings),
        ctx,
        p.user_id,
    )


async def cleanup(
    ctx: JobContext, payload: dict[str, Any], *, storage: Storage | None = None
) -> dict[str, Any]:
    p = CleanupPayload.model_validate(payload)
    storage = storage or build_storage(get_settings())
    await workspace_export.cleanup(storage, ctx.workspace_id, p.export_id)
    return {"outcome": "deleted"}
