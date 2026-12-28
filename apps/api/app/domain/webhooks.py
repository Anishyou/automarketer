"""Webhooks (FR-G6): the addresses a workspace wants told about its posts."""

import uuid
from datetime import datetime
from typing import Literal

from sqlalchemy import DateTime, LargeBinary, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped

WebhookEvent = Literal["post.needs_review", "post.published", "post.failed"]

# Failed attempts in a row after which nothing is sent until a test gets through.
OFF_AFTER = 50


def secret_aad(webhook_id: uuid.UUID) -> bytes:
    """The purpose label keeps other secrets apart; the id stops a blob moving webhooks."""
    return b"webhooks.secret:" + webhook_id.bytes


class Webhook(WorkspaceScoped, Base):
    """One address; `secret` is a SecretBox blob (NFR-S6). `last_status` is the HTTP status of the
    latest attempt, NULL when there was no answer; both `last_*` are NULL before the first one.
    `failures` counts the failed attempts since the last one that got through."""

    __tablename__ = "webhooks"

    url: Mapped[str] = mapped_column(String(2000))
    events: Mapped[list[WebhookEvent]] = mapped_column(JSONB)
    secret: Mapped[bytes] = mapped_column(LargeBinary)
    last_delivery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[int | None]
    failures: Mapped[int] = mapped_column(server_default="0")

    @property
    def off(self) -> bool:
        return self.failures >= OFF_AFTER
