import uuid
from datetime import datetime
from typing import Literal, get_args

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped
from app.domain.posts import _one_of

AttemptStatus = Literal["publishing", "succeeded", "failed", "unknown"]


class PublishAttempt(WorkspaceScoped, Base):
    """One publish call for one variant (FR-H3, FR-H6), written as `publishing` before the call
    (NFR-R2). `attempt_no` counts across rounds per variant; the key is
    f"{post_variant_id}:{attempt_no}"."""

    __tablename__ = "publish_attempts"
    __table_args__ = (
        UniqueConstraint("post_variant_id", "attempt_no"),
        CheckConstraint("attempt_no >= 1", name="attempt_no_positive"),
        CheckConstraint(_one_of("status", get_args(AttemptStatus)), name="status_valid"),
    )

    post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("posts.id", ondelete="CASCADE"), index=True
    )
    post_variant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("post_variants.id", ondelete="CASCADE")
    )
    platform: Mapped[str] = mapped_column(String(16))
    attempt_no: Mapped[int]
    round: Mapped[int]  # the post's publish_round when the attempt was made
    idempotency_key: Mapped[str] = mapped_column(String(80), unique=True)
    status: Mapped[str] = mapped_column(String(16))
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
    remote_id: Mapped[str | None] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(String(2048))
    export_key: Mapped[str | None] = mapped_column(String(200))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The route chosen at write-ahead (NFR-C1): a re-send keeps it, whatever sync did meanwhile.
    via_aggregator: Mapped[bool] = mapped_column(server_default=false())
    # Set once the post was removed from the platform (FR-H6); the attempt stays succeeded.
    unpublished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
