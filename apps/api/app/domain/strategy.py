import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import DateTime, ForeignKey, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.api.validation import CONTROL_CHARS
from app.db.base import Base, WorkspaceScoped

# The platforms posts go to; the compliance gate imports this one vocabulary.
Platform = Literal["instagram", "facebook", "gbp", "linkedin"]
PLATFORM_NAMES: dict[str, str] = {
    "instagram": "Instagram",
    "facebook": "Facebook",
    "gbp": "Google Business Profile",
    "linkedin": "LinkedIn",
}
# These posts have no field for a link: the partner gets it at the end of the text.
LINK_IN_TEXT: frozenset[Platform] = frozenset({"facebook", "linkedin"})
Objective = Literal["awareness", "traffic", "engagement", "conversions", "leads", "sales"]
Day = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

LANGUAGE = r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$"


def _unique[T](items: list[T]) -> list[T]:
    if len(set(items)) != len(items):
        raise ValueError("must not repeat an item")
    return items


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# Limits are patterns and item counts only, so ContentPillars is valid in OpenAI strict mode.
type PillarName = Annotated[
    str, Field(pattern=rf"^[^\s{CONTROL_CHARS}][^{CONTROL_CHARS}]{{0,39}}$")
]
type Angle = Annotated[str, Field(pattern=rf"^[^{CONTROL_CHARS}]{{1,120}}$")]


class Pillar(_Strict):
    name: PillarName
    angles: Annotated[list[Angle], Field(min_length=1, max_length=5)]


def _unique_names(pillars: list[Pillar]) -> list[Pillar]:
    _unique([p.name.casefold() for p in pillars])
    return pillars


Pillars = Annotated[list[Pillar], AfterValidator(_unique_names)]


def _unique_tags(tags: list[str]) -> list[str]:
    _unique([t.casefold() for t in tags])  # BCP 47 tags are case-insensitive
    return tags


class ContentPillars(_Strict):
    """The LLM output for FR-D2."""

    pillars: Annotated[Pillars, Field(min_length=4, max_length=6)]


class Cadence(_Strict):
    per_week: int = Field(ge=1, le=7)
    auto: bool
    days: Annotated[list[Day], AfterValidator(_unique)]
    time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

    @model_validator(mode="after")
    def _days_when_manual(self) -> Self:
        if not self.auto and not self.days:
            raise ValueError("days must not be empty when auto is false")
        return self


class Mix(_Strict):
    images: int = Field(ge=0, le=100)
    carousels: int = Field(ge=0, le=100)
    videos: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _sums_to_100(self) -> Self:
        if self.images + self.carousels + self.videos != 100:
            raise ValueError("images, carousels and videos must sum to 100")
        return self


class StrategyFields(_Strict):
    """A brand's strategy (FR-D1), stored as strategies.fields."""

    objective: Objective
    cadence: Annotated[dict[Platform, Cadence], Field(min_length=1, max_length=4)]
    pillars: Annotated[Pillars, Field(max_length=6)]
    languages: Annotated[
        list[Annotated[str, Field(pattern=LANGUAGE)]],
        Field(min_length=1, max_length=5),
        AfterValidator(_unique_tags),
    ]
    mix: Mix
    campaign_starts_on: date | None
    campaign_ends_on: date | None

    @model_validator(mode="after")
    def _ends_after_start(self) -> Self:
        start, end = self.campaign_starts_on, self.campaign_ends_on
        if start is not None and end is not None and end < start:
            raise ValueError("campaign_ends_on must not be before campaign_starts_on")
        return self


class StrategyIn(StrategyFields):
    pillars: Annotated[Pillars, Field(min_length=4, max_length=6)]
    autopilot: bool


class StrategyOut(StrategyFields):
    brand_id: uuid.UUID
    autopilot: bool
    proposed: bool  # not saved yet: the defaults, or a row only the pillars job wrote
    saved_at: datetime | None
    pillars_job_id: uuid.UUID | None
    country: str | None  # the brand's own setting, changed by PATCH /v1/brands/{brand_id}


class Strategy(WorkspaceScoped, Base):
    """A brand's one strategy (FR-D1). saved_at NULL means proposed: the pillars job (FR-D2) may
    still fill its pillars; once a user saves it, only PUT changes it."""

    __tablename__ = "strategies"

    brand_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), unique=True
    )
    fields: Mapped[dict[str, Any]] = mapped_column(JSONB)  # a StrategyFields dump
    autopilot: Mapped[bool] = mapped_column(server_default=text("false"))
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pillars_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
