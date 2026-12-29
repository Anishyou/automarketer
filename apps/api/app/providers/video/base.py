"""The VideoProvider interface (FR-F1, FR-F8) and the slideshow's timings."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal, Protocol, Self

from pydantic import BaseModel, Field, model_validator

from app.providers.video.templates import DEFAULT, Template, template

SIZES = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}
FPS = 30
XFADE_S = 0.5
TITLE_S = 2.0
END_S = 3.0
MAX_DURATION_S = 60.0


class Scene(BaseModel):
    image: bytes
    duration_s: float = Field(ge=1.5, le=4.0)
    caption: str | None = Field(default=None, max_length=120)


class SlideshowSpec(BaseModel):
    aspect: Literal["9:16", "1:1", "16:9"]
    scenes: list[Scene] = Field(min_length=1)
    title: str | None = Field(default=None, max_length=80)
    cta: str | None = Field(default=None, max_length=60)
    handle: str | None = Field(default=None, max_length=40)
    logo: bytes | None = None
    font: bytes | None = None  # a brand TTF/OTF
    template: Template = Field(default_factory=lambda: template(DEFAULT))
    colour: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")  # the brand's first

    @property
    def has_end_card(self) -> bool:
        return bool(self.cta or self.handle or self.logo)

    @property
    def segment_durations(self) -> list[float]:
        """Title card, scenes, end card, in playing order."""
        title = [TITLE_S] if self.title else []
        end = [END_S] if self.has_end_card else []
        return title + [s.duration_s for s in self.scenes] + end

    @property
    def expected_duration_s(self) -> float:
        durations = self.segment_durations
        return sum(durations) - XFADE_S * (len(durations) - 1)

    @model_validator(mode="after")
    def _check_total(self) -> Self:
        if self.expected_duration_s > MAX_DURATION_S:
            raise ValueError(f"the video would be longer than {MAX_DURATION_S:g} s")
        return self


@dataclass(frozen=True)
class RenderedVideo:
    data: bytes
    width: int
    height: int
    duration_s: float
    fps: int
    codec: str
    content_type: str = "video/mp4"


class RenderControl(Protocol):
    """Progress and cancel hooks; a worker's JobContext fits as is."""

    async def set_progress(self, pct: int) -> None: ...

    async def raise_if_cancelled(self) -> None: ...


class VideoProvider(ABC):
    @abstractmethod
    async def render(self, spec: SlideshowSpec, control: RenderControl) -> RenderedVideo:
        """Raises ProviderError on bad input or a failed render."""
