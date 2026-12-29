"""The ImageProvider interface and the PromptSpec it is prompted from (FR-E3)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Colour = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
Item = Annotated[str, StringConstraints(min_length=1, max_length=80)]

NO_TEXT = "No text, letters, logos or watermarks anywhere in the image."


class PromptSpec(BaseModel):
    subject: str = Field(min_length=1, max_length=500)
    style: str = Field("", max_length=200)
    colours: list[Colour] = Field(default_factory=list, max_length=6)
    must: list[Item] = Field(default_factory=list, max_length=10)
    avoid: list[Item] = Field(default_factory=list, max_length=10)
    negative_prompt: str = Field("", max_length=300)
    aspect: Literal["1:1", "4:5", "9:16", "16:9"] = "1:1"
    n: int = Field(1, ge=1, le=4)
    allow_text: bool = False
    seed: int | None = Field(None, ge=0, lt=2**31)


def build_prompt(spec: PromptSpec) -> str:
    """The exact prompt sent; the negative prompt is folded into "Avoid:" (no API field for it)."""
    avoid = [*spec.avoid, *([spec.negative_prompt] if spec.negative_prompt else [])]
    parts = [
        spec.subject,
        f"Style: {spec.style}." if spec.style else "",
        f"Colours: {', '.join(spec.colours)}." if spec.colours else "",
        f"Include: {', '.join(spec.must)}." if spec.must else "",
        f"Avoid: {', '.join(avoid)}." if avoid else "",
        "" if spec.allow_text else NO_TEXT,
    ]
    return " ".join(p for p in parts if p)


@dataclass(frozen=True)
class GeneratedImage:
    data: bytes
    seed: int | None


@dataclass(frozen=True)
class ImageResult:
    images: list[GeneratedImage]
    input_tokens: int
    output_tokens: int


def build_edit_prompt(instruction: str, *, masked: bool) -> str:
    """The exact prompt sent to edit a photo (FR-C4)."""
    parts = [
        f"Edit this photo: {instruction}.",
        "Only the transparent area of the mask may change." if masked else "",
        "Change nothing else: keep people, products and writing in it exactly as they are.",
        "Add no text, letters, logos or watermarks.",
    ]
    return " ".join(p for p in parts if p)


class ImageProvider(ABC):
    edits = True  # whether it can change a photo by an instruction (`edit`)

    @abstractmethod
    async def generate(
        self, *, model: str, prompt: str, aspect: str, n: int, seed: int | None
    ) -> ImageResult:
        """Exactly `n` images, or raises ProviderError."""

    @abstractmethod
    async def edit(
        self, *, model: str, prompt: str, image: bytes, mask: bytes | None, size: tuple[int, int]
    ) -> ImageResult:
        """One image: `image` changed as the prompt says, or raises ProviderError. `image` and
        `mask` are PNGs of `size` (sides divisible by 16); the mask is transparent where the image
        may change."""
