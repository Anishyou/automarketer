import uuid
from typing import Any, Literal

from sqlalchemy import ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped

AuditAction = Literal[
    "login",
    "api_key.created",
    "api_key.revoked",
    "member.invited",
    "invite.role_changed",
    "invite.cancelled",
    "invite.declined",
    "member.joined",
    "member.role_changed",
    "member.removed",
    "social_account.connected",
    "social_account.disconnected",
    "post.publish_requested",
    "post.published",
    "post.unpublished",
    "autopilot.turned_on",
    "autopilot.turned_off",
    "client_link.created",
    "client_link.removed",
    "whatsapp.connected",
    "whatsapp.disconnected",
    "webhook.created",
    "webhook.removed",
    "workspace.export_requested",
    "workspace.deletion_planned",
    "workspace.deletion_cancelled",
]


class AuditEvent(WorkspaceScoped, Base):
    """One security-relevant action (FR-A6), kept a year (NFR-S8). `actor_id` is NULL for what
    AutoMarketer did itself, such as a scheduled publish; `api_key_id` is set when an API key acted
    for the actor. `details` holds names and ids, never a secret."""

    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_workspace_id_id", "workspace_id", "id"),)

    # An AuditAction, without a CHECK: a new action would need a migration for it.
    action: Mapped[str] = mapped_column(String(40))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    api_key_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("api_keys.id", ondelete="SET NULL")
    )
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
