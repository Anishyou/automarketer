import uuid

from sqlalchemy import ForeignKey, Index, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped


class Brand(WorkspaceScoped, Base):
    """A brand the workspace markets (FR-B1). Later jobs add the profile columns."""

    __tablename__ = "brands"

    website_url: Mapped[str | None] = mapped_column(String(2048))  # NULL for manual brands (FR-B7)


class CrawlPage(WorkspaceScoped, Base):
    """One raw page a crawl job stored, kept 30 days for debugging (FR-B8, NFR-S8)."""

    __tablename__ = "crawl_pages"
    __table_args__ = (Index("ix_crawl_pages_created_at", "created_at"),)

    brand_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]  # fetch order, from 0
    url: Mapped[str] = mapped_column(Text)  # the final URL after redirects
    status_code: Mapped[int]
    content_type: Mapped[str] = mapped_column(String(255))
    content: Mapped[bytes] = mapped_column(LargeBinary)
