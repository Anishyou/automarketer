"""The "publish_notice" job (FR-H4): one publish-failed or export-ready email to one member,
enqueued by the publisher's terminal write (app/services/approval/notices.py)."""

import uuid
from typing import Any, Literal

from pydantic import BaseModel

from app.core.settings import get_settings
from app.providers.email import build_email
from app.providers.email.base import EmailProvider
from app.services.approval import notice_email
from app.workers.queue import JobContext


class PublishNoticePayload(BaseModel):
    post_id: uuid.UUID
    user_id: uuid.UUID
    round: int
    kind: Literal["failed", "exported"]


async def run(
    ctx: JobContext, payload: dict[str, Any], *, email: EmailProvider | None = None
) -> dict[str, Any]:
    p = PublishNoticePayload.model_validate(payload)
    return await notice_email.send(
        ctx.queue.engine,
        email or build_email(get_settings()),
        ctx=ctx,
        post_id=p.post_id,
        user_id=p.user_id,
        round=p.round,
        kind=p.kind,
    )
