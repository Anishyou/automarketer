import uuid
from datetime import datetime, time
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    Time,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, WorkspaceScoped

Digest = Literal["daily", "weekly", "off"]


class Brand(WorkspaceScoped, Base):
    """A brand the workspace markets (FR-B1). Later jobs add the profile columns."""

    __tablename__ = "brands"
    __table_args__ = (
        CheckConstraint("digest IN ('daily', 'weekly', 'off')", name="digest_valid"),
        CheckConstraint(
            "(quiet_start IS NULL AND quiet_end IS NULL)"
            " OR (quiet_start IS NOT NULL AND quiet_end IS NOT NULL AND quiet_start <> quiet_end)",
            name="quiet_hours_valid",
        ),
    )

    website_url: Mapped[str | None] = mapped_column(String(2048))  # NULL for manual brands (FR-B7)
    # Calendar slots are planned in this IANA zone (FR-H7), with the country's holidays (FR-D6).
    timezone: Mapped[str] = mapped_column(String(64), server_default=text("'UTC'"))
    country: Mapped[str | None] = mapped_column(String(2))  # ISO 3166-1 alpha-2
    region: Mapped[str | None] = mapped_column(String(32))  # a holidays subdivision of country
    # The approval email (FR-G6): its cadence, the brand-local quiet window [start, end) it waits
    # out, and the next send (NULL until the scheduler computes it).
    digest: Mapped[str] = mapped_column(String(8), server_default=text("'daily'"))
    quiet_start: Mapped[time | None] = mapped_column(Time)
    quiet_end: Mapped[time | None] = mapped_column(Time)
    digest_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    # FR-E4: post generation draws the profile's first colour as a band on image posts.
    brand_bar: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # FR-N4: a caption the user says sounds like the brand, shown to the writer as an example.
    voice_example: Mapped[str | None] = mapped_column(Text)
    # FR-E1: the tick writes no drafts while this is in the future, so owner photos can arrive
    # first (app/services/photo_requests.py moves it); NULL = not held.
    drafts_held_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # FR-I5: the next weekly learnings (NULL until the scheduler computes it) and the last ones.
    learnings_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    learnings_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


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
    extraction: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # a PageExtraction (FR-B3)


LogoSource = Literal["json_ld", "img", "apple_touch_icon", "icon", "og_image"]  # best first


class Heading(BaseModel):
    level: int
    text: str


class PageImage(BaseModel):
    url: str
    alt: str | None
    width: int | None
    height: int | None


class LogoCandidate(BaseModel):
    url: str
    source: LogoSource


class Colour(BaseModel):
    hex: str  # "#rrggbb"
    source: Literal["logo", "hero"]
    url: str


class SocialLink(BaseModel):
    platform: str
    url: str


class PageExtraction(BaseModel):
    """What one crawled page says about the brand (FR-B3); lists are in document order."""

    url: str | None = None  # the page URL relative links were resolved against
    title: str | None = None
    description: str | None = None
    og: dict[str, str] = {}
    twitter: dict[str, str] = {}
    json_ld: list[dict[str, Any]] = []
    headings: list[Heading] = []
    text: str = ""
    images: list[PageImage] = []
    logo_candidates: list[LogoCandidate] = []  # best source first
    colours: list[Colour] = []  # the home page only
    social_links: list[SocialLink] = []
    phones: list[str] = []
    emails: list[str] = []
    addresses: list[str] = []
    opening_hours: list[str] = []
    language: str | None = None
    truncated: bool = False  # a guard, a parser error or the deadline stopped reading early


class Evidence(BaseModel):
    # One of the crawl's page URLs (anything else is cleared to None), or an Instagram post (FR-N3).
    url: str
    snippet: str


# Only constraints OpenAI strict mode supports: ranges, patterns and item counts, no maxLength.
# Named aliases keep the generated schema names short (ProfileField_Strs_).
type Name = Annotated[str, Field(pattern=r"\S")]  # not blank
type Strs = Annotated[list[str], Field(max_length=30)]
type Products = Annotated[list[Product], Field(max_length=30)]
type Audiences = Annotated[list[Audience], Field(min_length=2, max_length=4)]
type Hex = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]
type Colours = Annotated[list[Hex], Field(max_length=30)]
type Offers = Annotated[list[Offer], Field(max_length=30)]


class ProfileField[T](BaseModel):
    value: T
    confidence: float = Field(ge=0, le=1)
    evidence: Evidence | None


class Industry(BaseModel):
    vertical: str
    speciality: str


class Product(BaseModel):
    name: str
    description: str


class Audience(BaseModel):
    who: str
    wants: str


class Tone(BaseModel):
    words: Strs
    dos: Strs
    donts: Strs


class Offer(BaseModel):
    what: str
    when: str


class BrandProfile(BaseModel):
    """What the brand is (FR-B4), synthesised from the crawl and edited by the user (FR-B5)."""

    name: ProfileField[Name]
    tagline: ProfileField[str]
    description: ProfileField[str]
    industry: ProfileField[Industry]
    products: ProfileField[Products]
    usps: ProfileField[Strs]
    audiences: ProfileField[Audiences]
    tone: ProfileField[Tone]
    colours: ProfileField[Colours]
    fonts: ProfileField[Strs]
    locations: ProfileField[Strs]
    languages: ProfileField[Strs]
    offers: ProfileField[Offers]
    hashtags: ProfileField[Strs]
    competitors: ProfileField[Strs]


class BrandProfileVersion(WorkspaceScoped, Base):
    """One saved BrandProfile (FR-B5). Numbered versions are history, the highest is current;
    version NULL is the one draft a re-crawl leaves for the user to accept or discard."""

    __tablename__ = "brand_profile_versions"
    __table_args__ = (
        UniqueConstraint("brand_id", "version"),
        Index(
            "uq_brand_profile_versions_brand_id_draft",
            "brand_id",
            unique=True,
            postgresql_where=text("version IS NULL"),
        ),
    )

    brand_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int | None]
    fields: Mapped[dict[str, Any]] = mapped_column(JSONB)  # a BrandProfile dump
    edited: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    note: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), unique=True
    )
