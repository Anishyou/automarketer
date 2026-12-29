import uuid
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, Text, false
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped

LIMIT = 1500  # FR-I5: characters of a brand's current learnings, together
TEXT_MAX = 300  # of one learning

EndReason = Literal["replaced", "removed"]


class Learning(WorkspaceScoped, Base):
    """One thing a brand's posts taught (FR-I5). The current ones (`ended_at` NULL) are its
    BrandLearnings block, which every post and calendar prompt gets; the others are its history.
    The weekly job may end a current one, unless it is pinned."""

    __tablename__ = "learnings"
    __table_args__ = (
        CheckConstraint(
            "(ended_at IS NULL AND ended_reason IS NULL)"
            " OR (ended_at IS NOT NULL AND ended_reason IN ('replaced', 'removed'))",
            name="ended_valid",
        ),
        Index("ix_learnings_brand_id_ended_at", "brand_id", "ended_at"),
    )

    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str] = mapped_column(Text)
    # The posts behind it: [{"variant_id", "metric", "value"}], the number as it was then.
    posts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    pinned: Mapped[bool] = mapped_column(Boolean, server_default=false())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_reason: Mapped[str | None] = mapped_column(String(8))  # an EndReason
    ended_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
