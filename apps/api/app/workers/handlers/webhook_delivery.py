"""The "webhook_delivery" job (FR-G6): one signed request to one address about one event, queued by
app/services/webhooks.py."""

import uuid
from typing import Any

from pydantic import BaseModel

from app.core.safe_http import SafeHttpClient
from app.core.security import secret_box
from app.core.settings import get_settings
from app.domain.webhooks import WebhookEvent
from app.services import webhooks
from app.workers.queue import JobContext


class WebhookDeliveryPayload(BaseModel):
    webhook_id: uuid.UUID
    event: WebhookEvent
    occurred_at: str
    data: dict[str, Any]


async def run(
    ctx: JobContext, payload: dict[str, Any], *, client: SafeHttpClient | None = None
) -> dict[str, Any]:
    p = WebhookDeliveryPayload.model_validate(payload)
    http = client or SafeHttpClient(timeout=webhooks.TIMEOUT)
    try:
        return await webhooks.deliver(
            ctx.queue.engine,
            http,
            secret_box(get_settings()),
            ctx,
            p.webhook_id,
            p.event,
            p.occurred_at,
            p.data,
        )
    finally:
        if client is None:
            await http.aclose()
