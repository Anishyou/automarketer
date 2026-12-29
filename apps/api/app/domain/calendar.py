import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped


class CalendarSlot(WorkspaceScoped, Base):
    """One planned post on a brand's calendar (FR-D3): when, where, which pillar and format, and
    the idea with what it cites (FR-D6). Post generation (V0-21) attaches posts to slots."""

    __tablename__ = "calendar_slots"
    __table_args__ = (Index("ix_calendar_slots_brand_id_starts_at", "brand_id", "starts_at"),)

    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
    platform: Mapped[str] = mapped_column(String(16))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # UTC
    pillar: Mapped[str] = mapped_column(String(40))
    format: Mapped[str] = mapped_column(String(16))  # image | carousel | video
    idea: Mapped[str] = mapped_column(Text)
    why_now: Mapped[str] = mapped_column(Text)
    cites_kind: Mapped[str] = mapped_column(String(16))  # holiday | offer | weather | season
    cites_label: Mapped[str] = mapped_column(Text)
