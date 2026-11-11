import uuid
from typing import Literal, get_args

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped
from app.domain.posts import _one_of

UaClass = Literal["in_app", "mobile", "desktop", "other"]


class ShortLink(WorkspaceScoped, Base):
    """One tracked link per (variant, original URL) (FR-I7), written when the variant is first
    sent. Every later send reuses `short_url` as stored, so its content never changes."""

    __tablename__ = "short_links"
    __table_args__ = (UniqueConstraint("post_variant_id", "url_hash"),)

    brand_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), index=True
    )
    post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("posts.id", ondelete="CASCADE"), index=True
    )
    post_variant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("post_variants.id", ondelete="CASCADE")
    )
    platform: Mapped[str] = mapped_column(String(16))
    code: Mapped[str] = mapped_column(String(11), unique=True)
    url_hash: Mapped[str] = mapped_column(String(64))  # sha256 hex of the URL as found
    short_url: Mapped[str] = mapped_column(Text)  # the full short URL as sent
    target_url: Mapped[str] = mapped_column(Text)  # the ASCII redirect target with UTM


class LinkClick(WorkspaceScoped, Base):
    """One logged click on a short link; `created_at` is the click time. Nothing about the
    visitor is kept beyond these columns: no IP, user agent, full referrer or cookie."""

    __tablename__ = "link_clicks"
    __table_args__ = (
        CheckConstraint(_one_of("ua_class", get_args(UaClass)), name="ua_class_valid"),
        Index("ix_link_clicks_brand_id_created_at", "brand_id", "created_at"),
        Index("ix_link_clicks_post_variant_id_created_at", "post_variant_id", "created_at"),
    )

    short_link_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("short_links.id", ondelete="CASCADE"), index=True
    )
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id", ondelete="CASCADE"))
    post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("posts.id", ondelete="CASCADE"), index=True
    )
    post_variant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("post_variants.id", ondelete="CASCADE")
    )
    platform: Mapped[str] = mapped_column(String(16))
    ua_class: Mapped[str] = mapped_column(String(16))
    referrer_host: Mapped[str | None] = mapped_column(String(253))
