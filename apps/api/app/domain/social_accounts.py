"""Social accounts (FR-H8, NFR-C1, NFR-S6): a brand's aggregator profile, holding its profile key
encrypted, and one row per platform connection, the consent record."""

import re
import uuid
from datetime import datetime
from typing import Literal, get_args

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, LargeBinary, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.security import SecretBox, SecretUnreadable
from app.db.base import Base, WorkspaceScoped
from app.domain.posts import _one_of

# The platforms the aggregator connects in V0, in the order they are listed.
SocialPlatform = Literal["instagram", "facebook", "gbp"]
SOCIAL_PLATFORMS: tuple[SocialPlatform, ...] = get_args(SocialPlatform)
# Also keeps CR and LF out of the Profile-Key header.
PROFILE_KEY_RE = re.compile(r"[A-Za-z0-9_-]{1,128}")


def profile_key_aad(brand_id: uuid.UUID) -> bytes:
    """The purpose label keeps other secrets apart; the brand id stops a blob moving brands."""
    return b"aggregator_profiles.profile_key:" + brand_id.bytes


def read_profile_key(box: SecretBox, blob: bytes, brand_id: uuid.UUID) -> str:
    """The plaintext key; SecretUnreadable when it can't be decrypted or is not a profile key."""
    key = box.decrypt(blob, profile_key_aad(brand_id))
    if not PROFILE_KEY_RE.fullmatch(key):
        raise SecretUnreadable
    return key


class AggregatorProfile(WorkspaceScoped, Base):
    """The brand's profile at the aggregator; `profile_key` is a SecretBox blob."""

    __tablename__ = "aggregator_profiles"

    brand_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), unique=True
    )
    profile_key: Mapped[bytes] = mapped_column(LargeBinary)
    # The member who last opened the partner page.
    connect_requested_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    connect_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SocialAccount(WorkspaceScoped, Base):
    """One connection of a platform; never deleted or reused, a reconnect adds a row.
    `created_at` is when it was first seen."""

    __tablename__ = "social_accounts"
    __table_args__ = (
        CheckConstraint(_one_of("platform", SOCIAL_PLATFORMS), name="platform_valid"),
        Index(
            "uq_social_accounts_brand_id_platform_current",
            "brand_id",
            "platform",
            unique=True,
            postgresql_where=text("disconnected_at IS NULL"),
        ),
    )

    brand_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), index=True
    )
    platform: Mapped[str] = mapped_column(String(16))
    handle: Mapped[str | None] = mapped_column(String(200))
    # The member who opened the partner page in which this connection was made.
    consented_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    consented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
