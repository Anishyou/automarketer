"""Vertical guides (FR-B6): what images for a brand's vertical must show and avoid, from
verticals.yaml next to this file."""

import functools
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.providers.image.base import Item

GUIDES = Path(__file__).with_name("verticals.yaml")

Items = Annotated[list[Item], Field(min_length=1, max_length=10)]


class VerticalGuide(BaseModel):
    model_config = ConfigDict(extra="forbid")

    must: Items
    avoid: Items
    angles: Items


def load_guides(path: Path) -> dict[str, VerticalGuide]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    guides = {str(k): VerticalGuide.model_validate(v) for k, v in raw.items()}
    if "default" not in guides:
        raise ValueError(f"{path} has no default guide")
    return guides


@functools.cache
def _shipped() -> dict[str, VerticalGuide]:
    return load_guides(GUIDES)


def guide_for(vertical: str | None) -> VerticalGuide:
    """The guide for `vertical`, or the default one when it is unknown or None."""
    guides = _shipped()
    return guides.get((vertical or "").strip().lower(), guides["default"])
