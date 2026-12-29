import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped


class PhotoRequest(WorkspaceScoped, Base):
    """A link the owner opens to send photos (FR-N1). The token is stored only as its sha256;
    brand name, vertical and sender are snapshots taken when the request is made."""

    __tablename__ = "photo_requests"
    __table_args__ = (CheckConstraint("num_nonnulls(email, phone) = 1", name="one_recipient"),)

    brand_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), index=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    # Where the link went: an email or a WhatsApp number (E.164).
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(16))
    brand_name: Mapped[str] = mapped_column(String(120))
    vertical: Mapped[str | None] = mapped_column(String(64))
    sender_name: Mapped[str] = mapped_column(Text)
    sender_email: Mapped[str] = mapped_column(String(320))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    pin: Mapped[str | None] = mapped_column(String(4))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    files_received: Mapped[int] = mapped_column(server_default="0")
    pin_failures: Mapped[int] = mapped_column(server_default="0")
