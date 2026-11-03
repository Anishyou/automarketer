import uuid
from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped


class UsageRecord(WorkspaceScoped, Base):
    """One provider call and what it cost (FR-L2). Outlives its job: jobs are purged (NFR-S8)."""

    __tablename__ = "usage_records"

    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(16, 8))
    duration_ms: Mapped[int]
    error: Mapped[str | None] = mapped_column(String(64))  # ProviderError.code; NULL on success
