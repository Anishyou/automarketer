import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Any, Literal, get_args

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, WorkspaceScoped
from app.domain.calendar import CalendarSlot

PostStatus = Literal[
    "draft",
    "generating",
    "needs_review",
    "approved",
    "rejected",
    "scheduled",
    "publishing",
    "published",
    "exported",  # every variant done, at least one as an export ZIP left to post by hand
    "failed",
    "skipped",  # declined from the approval email (FR-G7): this version won't go out
]
AlternativeKind = Literal["caption", "image"]
VisualSource = Literal["owner", "uploaded", "crawled", "generated", "none"]


def _one_of(column: str, values: Iterable[str]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


class PostVariant(WorkspaceScoped, Base):
    """A post's copy and visual for one platform (FR-E1, FR-E2). `ai_generated` is true only for a
    generated image; publishers and the "AI image" badge read it (FR-N2)."""

    __tablename__ = "post_variants"
    __table_args__ = (
        UniqueConstraint("post_id", "platform"),
        CheckConstraint(
            _one_of("visual_source", get_args(VisualSource)), name="visual_source_valid"
        ),
    )

    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"))
    platform: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)  # hook, body and CTA; the caption adds the hashtags
    hashtags: Mapped[list[str]] = mapped_column(JSONB)  # without the leading "#"
    alt_text: Mapped[str] = mapped_column(Text)
    first_comment: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(2048))
    language: Mapped[str] = mapped_column(String(35))
    visual_source: Mapped[str] = mapped_column(String(16))
    asset_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("assets.id", ondelete="SET NULL"), index=True
    )
    # A carousel's photos after `asset_id`, in order (FR-E2): original asset ids. One that was
    # deleted meanwhile is left out wherever the post is shown or sent.
    slides: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    ai_generated: Mapped[bool]
    visual_reason: Mapped[str] = mapped_column(Text)
    review_flags: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)  # ReviewFlag dumps


class PostAlternative(WorkspaceScoped, Base):
    """FR-E6: one of the captions or images offered in place of a variant's. The ones nobody chose
    stay, for A/B tests (FR-I4)."""

    __tablename__ = "post_alternatives"
    __table_args__ = (
        CheckConstraint(_one_of("kind", get_args(AlternativeKind)), name="kind_valid"),
        Index("ix_post_alternatives_post_id_id", "post_id", "id"),
    )

    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"))
    platform: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(8))
    job_id: Mapped[uuid.UUID]  # the job that made it and its siblings; that row is purged
    # A caption's values, in their stored form, or an image's asset.
    text: Mapped[str | None] = mapped_column(Text)
    hashtags: Mapped[list[str] | None] = mapped_column(JSONB)
    first_comment: Mapped[str | None] = mapped_column(Text)
    asset_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("assets.id", ondelete="CASCADE"), index=True
    )
    chosen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Post(WorkspaceScoped, Base):
    """The post for one calendar slot (CalendarSlot 1-1 Post), with its platform variants."""

    __tablename__ = "posts"
    __table_args__ = (
        CheckConstraint(_one_of("status", get_args(PostStatus)), name="status_valid"),
        Index("ix_posts_brand_id_id", "brand_id", "id"),
        Index("ix_posts_status_publish_at", "status", "publish_at"),
        Index("ix_posts_workspace_id_status", "workspace_id", "status"),  # the review queue
        Index(
            "ix_posts_auto_approve_at",
            "auto_approve_at",
            postgresql_where=text("auto_approve_at IS NOT NULL"),
        ),
    )

    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id", ondelete="CASCADE"))
    slot_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("calendar_slots.id", ondelete="CASCADE"), unique=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[str] = mapped_column(String(16))
    # Every ReviewEvent adds 1 (FR-G1..G4); approve, reject and edit send it as base_version.
    version: Mapped[int] = mapped_column(server_default=text("1"))
    # The review_check or post_regeneration job the post waits for.
    pending_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
    # FR-G4: when autopilot approves this version, once the approvers were told; NULL otherwise.
    auto_approve_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Publishing (FR-H3, app/services/publishing.py): the next or last run time, the claimed job,
    # why it failed, the approval round and the recoveries in that round.
    publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    publish_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
    failure_reason: Mapped[str | None] = mapped_column(Text)
    publish_round: Mapped[int] = mapped_column(server_default="0")
    publish_recoveries: Mapped[int] = mapped_column(server_default="0")
    # Due before its slot only as a ZIP (scheduler.AHEAD_UNCONNECTED): a run that finds the platform
    # connected by then waits for the slot.
    export_ahead: Mapped[bool] = mapped_column(server_default=false())

    slot: Mapped[CalendarSlot] = relationship(lazy="joined", viewonly=True)
    # selectin: one variants query for a whole page of posts.
    variants: Mapped[list[PostVariant]] = relationship(
        lazy="selectin", viewonly=True, order_by=PostVariant.created_at
    )
