import uuid
from decimal import Decimal

from sqlalchemy import ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped


class UsageRecord(WorkspaceScoped, Base):
    """One provider call and what it cost (FR-L2). Outlives its job: jobs are purged (NFR-S8)."""

    __tablename__ = "usage_records"
    __table_args__ = (
        Index("ix_usage_records_workspace_id_created_at", "workspace_id", "created_at"),
    )

    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
    # The calendar slot whose post the call served (FR-L6): the slot exists before its post does.
    # NULL for calls about the whole brand, such as its profile or calendar.
    slot_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("calendar_slots.id", ondelete="SET NULL"), index=True
    )
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(16, 8))
    duration_ms: Mapped[int]
    error: Mapped[str | None] = mapped_column(String(64))  # ProviderError.code; NULL on success
