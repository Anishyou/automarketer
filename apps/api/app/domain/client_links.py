import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped

NAME_MAX = 80


class ClientLink(WorkspaceScoped, Base):
    """A client's link to a brand's posts in review (FR-G5): approve and comment, nothing else. Its
    token is signed from this row (app/services/client_links.py) and works while whoever made it
    may approve posts themselves; deleting the row ends it."""

    __tablename__ = "client_links"

    brand_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), index=True
    )
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(NAME_MAX))  # who it is for; signs what they do
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PostComment(WorkspaceScoped, Base):
    """What a client wrote about a post. It holds autopilot: a person answers it by editing,
    approving or rejecting the post."""

    __tablename__ = "post_comments"
    __table_args__ = (Index("ix_post_comments_post_id_id", "post_id", "id"),)

    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"))
    client_link_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("client_links.id", ondelete="SET NULL")
    )
    author: Mapped[str] = mapped_column(String(NAME_MAX))
    body: Mapped[str] = mapped_column(Text)
    post_version: Mapped[int]  # the version they wrote about
