"""The slideshow templates (FR-F7), read from templates/*.yaml: layout, type and animation."""

from functools import cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).parent / "templates"
DEFAULT = "clean"

Paint = Literal["black", "white", "brand"]  # brand: the brand's first colour, else black


class CaptionStyle(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    position: Literal["top", "middle", "bottom"]
    size: float = Field(gt=0, le=0.2)  # of the frame's shorter side
    box: Paint
    band: bool = False  # the box goes from edge to edge
    uppercase: bool = False
    weight: float = Field(default=0, ge=0, le=0.05)  # a stroke, as a share of the text size


class Template(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z]+$")
    label: str
    description: str
    transition: Literal["fade", "slideleft", "smoothup"]  # an ffmpeg xfade name
    zoom: float = Field(ge=0, le=0.3)  # Ken Burns: how far it zooms in over a scene
    card: Paint  # behind the title and the end card
    caption: CaptionStyle


@cache
def templates() -> dict[str, Template]:
    """By id; the default first."""
    found = [
        Template(id=path.stem, **yaml.safe_load(path.read_text(encoding="utf-8")))
        for path in sorted(ROOT.glob("*.yaml"))
    ]
    return {t.id: t for t in sorted(found, key=lambda t: t.id != DEFAULT)}


def template(ident: str) -> Template:
    """The template, or the default for one that no longer exists."""
    return templates().get(ident) or templates()[DEFAULT]
