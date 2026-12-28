"""A brand's voice (FR-N3): what its own Instagram posts say about how it writes."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint, false
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped

EmojiUse = Literal["rarely", "sometimes", "often"]


class VoiceTheme(BaseModel):
    name: str
    posts: int
    engagement: float | None  # likes and comments per post; None without numbers


class VoiceReading(BaseModel):
    """What the last import found. Tone and hashtags also go to the profile, as a draft."""

    words: list[str]
    dos: list[str]
    donts: list[str]
    emoji: EmojiUse
    emojis: list[str]  # the most used, best first
    hashtags: list[str]  # with #, most used first
    typical_length: int  # characters, the median
    themes: list[VoiceTheme]  # best first
    posts: int  # how many it was read from


class VoiceProfile(WorkspaceScoped, Base):
    """One row per brand, rewritten by every import."""

    __tablename__ = "voice_profiles"

    brand_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), unique=True
    )
    reading: Mapped[dict[str, Any]] = mapped_column(JSONB)  # a VoiceReading dump
    learned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))


class VoicePost(WorkspaceScoped, Base):
    """One of the brand's latest Instagram posts. The next import updates it, keeps `excluded` and
    deletes those that are no longer among the latest."""

    __tablename__ = "voice_posts"
    __table_args__ = (UniqueConstraint("brand_id", "remote_id"),)

    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id", ondelete="CASCADE"))
    remote_id: Mapped[str] = mapped_column(String(200))
    caption: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(String(2048))
    media_type: Mapped[str | None] = mapped_column(String(40))
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    likes: Mapped[int | None]
    comments: Mapped[int | None]
    excluded: Mapped[bool] = mapped_column(Boolean, server_default=false())
