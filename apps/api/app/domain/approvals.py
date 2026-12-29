import uuid
from datetime import datetime
from typing import Any, Literal, get_args

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped
from app.domain.posts import _one_of

LinkAction = Literal["approve", "skip"]
LinkChannel = Literal["email", "whatsapp"]


class ApprovalLink(WorkspaceScoped, Base):
    """One post in one recipient's approval email or WhatsApp message (FR-G7). Its Approve and Skip
    tokens are signed from this row (app/services/approval/links.py), so a resend rebuilds the same
    links; `shown` is what it showed, and `total`/`blocked` the digest's counts."""

    __tablename__ = "approval_links"
    __table_args__ = (
        CheckConstraint(_one_of("used_action", get_args(LinkAction)), name="used_action_valid"),
        CheckConstraint(_one_of("channel", get_args(LinkChannel)), name="channel_valid"),
        Index("ix_approval_links_job_id_user_id", "job_id", "user_id"),
    )

    post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("posts.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    channel: Mapped[str] = mapped_column(String(8), server_default=text("'email'"))
    post_version: Mapped[int]
    shown: Mapped[dict[str, Any]] = mapped_column(JSONB)
    total: Mapped[int]
    blocked: Mapped[int]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_action: Mapped[str | None] = mapped_column(String(8))
    # The post's version after this link's decision (= that decision's ReviewEvent.version).
    used_version: Mapped[int | None]
