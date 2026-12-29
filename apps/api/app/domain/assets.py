import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped


class Asset(WorkspaceScoped, Base):
    """One stored file (FR-C1..C5): an original, or a derived rendition linked by parent_id. Each
    row has its own storage key, asset_key(workspace_id, brand_id, id, ext)."""

    __tablename__ = "assets"
    __table_args__ = (
        # The library and the brand cards: the live originals, newest first.
        Index(
            "ix_assets_brand_id_id_live",
            "brand_id",
            "id",
            postgresql_where=text("parent_id IS NULL AND deleted_at IS NULL"),
        ),
        # FR-C2: a crawled image becomes an asset only once someone confirmed the rights.
        CheckConstraint(
            "source <> 'crawled' OR rights_confirmed_at IS NOT NULL", name="crawled_rights"
        ),
        # FR-E3: a generated image always says how it was made.
        CheckConstraint(
            "source <> 'generated' OR "
            "(prompt_used IS NOT NULL AND provider IS NOT NULL AND model IS NOT NULL)",
            name="generated_provenance",
        ),
    )

    brand_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), index=True
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("assets.id"), index=True)
    # The photo an "improve" began with (FR-C4). A version is an original of its own, with its own
    # renditions, so deleting either one leaves the other.
    version_of: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("assets.id", ondelete="SET NULL"), index=True
    )
    # original | thumbnail | 1:1 | 4:5 | 9:16 | 16:9 | overlay (a post's composite, FR-E4)
    # | fit:<platform> (made on demand for a platform that refuses the others, FR-H5)
    variant: Mapped[str] = mapped_column(String(16))
    type: Mapped[str] = mapped_column(String(16))  # image | logo | video | font
    source: Mapped[str] = mapped_column(String(16))  # uploaded | crawled | generated
    name: Mapped[str] = mapped_column(String(255))  # a label only, never part of a key (NFR-S2)
    ext: Mapped[str] = mapped_column(String(8))  # a key in storage.keys.CONTENT_TYPES
    size_bytes: Mapped[int]
    width: Mapped[int | None]
    height: Mapped[int | None]
    colours: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    focal_x: Mapped[float | None]
    focal_y: Mapped[float | None]
    tags: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    alt_text: Mapped[str] = mapped_column(Text, server_default="")
    origin_url: Mapped[str | None] = mapped_column(String(2048))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    rights_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rights_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # True only on a derived row that its parent's soft delete removed (a restore brings it back).
    deleted_with_parent: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Generated images (FR-E3): the prompt sent, the provider and model, the seed if it has one.
    prompt_used: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str | None] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(64))
    seed: Mapped[int | None] = mapped_column(BigInteger)
