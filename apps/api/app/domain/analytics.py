import uuid
from typing import Literal, get_args

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped
from app.domain.posts import _one_of

# In pull order; order by position in services.analytics.HORIZONS, never by the text.
Horizon = Literal[
    "1h", "24h", "72h", "7d", "14d", "21d", "28d", "35d", "42d", "49d", "56d", "63d", "70d", "77d",
    "84d",
]  # fmt: skip


class MetricSnapshot(WorkspaceScoped, Base):
    """One variant's platform metrics at one horizon (FR-I1); `created_at` is the fetch time.
    A null metric means the platform gave no value; `clicks` is the platform's own figure."""

    __tablename__ = "metric_snapshots"
    __table_args__ = (
        UniqueConstraint("post_variant_id", "horizon"),
        CheckConstraint(_one_of("horizon", get_args(Horizon)), name="horizon_valid"),
    )

    post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("posts.id", ondelete="CASCADE"), index=True
    )
    post_variant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("post_variants.id", ondelete="CASCADE")
    )
    platform: Mapped[str] = mapped_column(String(16))
    horizon: Mapped[str] = mapped_column(String(8))
    impressions: Mapped[int | None]
    reach: Mapped[int | None]
    likes: Mapped[int | None]
    comments: Mapped[int | None]
    shares: Mapped[int | None]
    saves: Mapped[int | None]
    clicks: Mapped[int | None]
