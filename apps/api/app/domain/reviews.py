import uuid
from typing import Any, Literal, get_args

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped
from app.domain.posts import _one_of

ReviewKind = Literal["approve", "reject", "edit", "undo", "regenerated", "skip", "regenerate"]
ReviewChannel = Literal["app", "email", "auto", "whatsapp", "client"]
RejectReason = Literal["off_brand", "wrong_facts", "bad_image", "tone", "other"]


class ReviewEvent(WorkspaceScoped, Base):
    """One review step on a post (FR-G1..G4); `version` is the post's version after it. The
    events of a rejected post stay, because its reasons feed learnings (FR-I5)."""

    __tablename__ = "review_events"
    __table_args__ = (
        CheckConstraint(_one_of("kind", get_args(ReviewKind)), name="kind_valid"),
        CheckConstraint(_one_of("channel", get_args(ReviewChannel)), name="channel_valid"),
        Index("ix_review_events_post_id_id", "post_id", "id"),
    )

    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"))
    actor_id: Mapped[uuid.UUID | None] = (
        mapped_column(  # NULL for "regenerated", autopilot, clients
            ForeignKey("users.id", ondelete="SET NULL")
        )
    )
    kind: Mapped[str] = mapped_column(String(16))
    # Where the step was taken: the app, a one-tap link in the approval email or
    # a WhatsApp message (FR-G7), autopilot ("auto", FR-G4), or a client's
    # link ("client", FR-G5, with the name it was made for in `client`).
    channel: Mapped[str] = mapped_column(String(8), server_default=text("'app'"))
    client: Mapped[str | None] = mapped_column(String(80))
    version: Mapped[int]
    reasons: Mapped[list[str] | None] = mapped_column(JSONB)  # reject only
    note: Mapped[str | None] = mapped_column(Text)  # what a reject or a regenerate asked for
    diff: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)  # edit only
