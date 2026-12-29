"""The "digest" job (FR-G6): one approval email per member who may approve, and WhatsApp messages
for who connected a number (FR-G7), enqueued by the
scheduler tick when the brands' digest is due."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.core.settings import get_settings
from app.providers.email import build_email
from app.providers.email.base import EmailProvider
from app.providers.messenger import build_messenger
from app.providers.messenger.base import Messenger
from app.providers.storage import build_storage
from app.providers.storage.base import Storage
from app.services.approval import digest
from app.workers.queue import JobContext


class DigestPayload(BaseModel):
    brand_ids: list[uuid.UUID]
    due_at: datetime


async def run(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    email: EmailProvider | None = None,
    messenger: Messenger | None = None,
    storage: Storage | None = None,
) -> dict[str, Any]:
    p = DigestPayload.model_validate(payload)
    settings = get_settings()
    return await digest.send(
        ctx.queue.engine,
        email or build_email(settings),
        messenger or build_messenger(settings),
        storage or build_storage(settings),
        ctx=ctx,
        brand_ids=p.brand_ids,
        due_at=p.due_at,
    )
