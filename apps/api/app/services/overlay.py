"""Overlay and branding templates (FR-E4): headline, logo and brand colour bar drawn by Pillow
inside each platform's safe zone, so the platform's own UI never covers them."""

import functools
import io
from dataclasses import dataclass
from typing import Annotated, Literal, Self

import structlog
from PIL import Image, ImageColor, ImageDraw
from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from app.core.errors import AppError
from app.core.text_layout import SHRINK_STEPS, load_font, text_image
from app.services import asset_media

log = structlog.get_logger()

Placement = Literal[
    "instagram_feed",
    "instagram_story",
    "instagram_reel",
    "facebook_feed",
    "facebook_story",
    "google_business",
]
Template = Literal["band", "caption", "corner"]

# Sizes relative to the canvas's shorter side; the logo's box is relative to the safe box.
HEADLINE_PX, PAD, BAR = 0.07, 0.02, 0.012
HEADLINE_H = 0.3  # the headline area's share of the safe box's height
LOGO_W, LOGO_H = 0.25, 0.12
BACKING = (0, 0, 0, 150)  # the video captions' dark translucent backing


@dataclass(frozen=True)
class SafeZone:
    size: tuple[int, int]  # canvas (w, h)
    box: tuple[int, int, int, int]  # safe (left, top, right, bottom) in canvas pixels


def _zone(w: int, h: int, top: int, right: int, bottom: int, left: int) -> SafeZone:
    return SafeZone((w, h), (left, top, w - right, h - bottom))


SAFE_ZONES: dict[Placement, SafeZone] = {
    "instagram_feed": _zone(1080, 1350, 68, 68, 68, 68),
    "instagram_story": _zone(1080, 1920, 250, 64, 340, 64),
    "instagram_reel": _zone(1080, 1920, 220, 120, 420, 64),
    "facebook_feed": _zone(1080, 1080, 54, 54, 54, 54),
    "facebook_story": _zone(1080, 1920, 250, 64, 340, 64),
    "google_business": _zone(1200, 1200, 60, 60, 60, 60),
}
HEADLINE_MAX = 80

Fraction = Annotated[float, Field(ge=0, le=1)]


class OverlaySpec(BaseModel):
    image: bytes
    placement: Placement
    template: Template
    headline: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=HEADLINE_MAX)] | None
    ) = None
    colour: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")] | None = None
    logo: bytes | None = None
    font: bytes | None = None  # a brand TTF/OTF
    focal: tuple[Fraction, Fraction] | None = None

    @field_validator("headline")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value or None

    @model_validator(mode="after")
    def _check_template(self) -> Self:
        if self.template == "band" and self.colour is None:
            raise ValueError("the band template needs a colour")
        if self.template == "corner" and self.headline:
            raise ValueError("the corner template has no headline")
        if not (self.headline or self.logo or self.colour):
            raise ValueError("give a headline, a logo or a colour")
        return self


@dataclass(frozen=True)
class Overlaid:
    data: bytes  # JPEG
    width: int
    height: int


def _glyph(ch: str) -> tuple[tuple[int, int], bytes]:
    mask = load_font(None, 32).getmask(ch)
    return mask.size, bytes(mask)


@functools.lru_cache(maxsize=4096)
def _drawn(ch: str) -> bool:
    return _glyph(ch) != _glyph("\uffff")  # a code point no face has


def can_render(text: str) -> bool:
    """Whether the bundled face draws every visible character (no font file: ASCII plus curly
    quotes and the ellipsis, not accents, currency signs, dashes, emoji or CJK)."""
    return all(_drawn(ch) for ch in text if not ch.isspace())


def _too_large() -> AppError:
    return AppError("image_too_large", 422, "This image is too large. Use one up to 25 MB.")


def _invalid_font() -> AppError:
    return AppError("invalid_font", 422, "We couldn't read this font. Use a TTF or OTF file.")


def _image(data: bytes) -> Image.Image:
    if len(data) > asset_media.MAX_IMAGE_BYTES:
        raise _too_large()
    kind, ext = asset_media.sniff(data)
    if kind != "image":
        raise asset_media.unsupported()
    return asset_media.decode(data, ext)


def _ink(colour: str) -> str:
    """Black or white, whichever has the higher WCAG contrast on colour (the web's inkOn)."""
    channels = [c / 255 for c in ImageColor.getrgb(colour)[:3]]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05
    return "white" if 1.05 / lum >= lum / 0.05 else "black"


def _headline(spec: OverlaySpec, unit: int, width: int, height: int, fill: str) -> Image.Image:
    """The headline shrunk until it fits width x height; untrusted metrics fail after the limit."""
    assert spec.headline is not None
    for step in range(SHRINK_STEPS):
        px = max(1, round(unit * HEADLINE_PX * 0.9**step))
        try:
            im = text_image(spec.headline, load_font(spec.font, px), width, height, fill)
        except OSError:  # FreeType reads glyph and hinting tables lazily, at the first render
            raise _invalid_font() from None
        if im is not None:
            return im
    raise AppError("headline_too_long", 422, "This headline doesn't fit. Shorten it.")


def _solid(size: tuple[int, int], colour: str) -> Image.Image:
    return Image.new("RGBA", size, ImageColor.getrgb(colour))


def compose(spec: OverlaySpec) -> Image.Image:
    """The base image cropped to the placement's canvas with the template drawn on it (RGB)."""
    if spec.font is not None:
        if len(spec.font) > asset_media.MAX_IMAGE_BYTES:
            raise _invalid_font()
        try:
            load_font(spec.font, 12)
        except Exception:  # every FreeType failure is a bad font
            raise _invalid_font() from None
    zone = SAFE_ZONES[spec.placement]
    base = _image(spec.image)
    if base.mode == "RGBA":  # transparent areas hold arbitrary RGB: flatten onto a white matte
        base = Image.alpha_composite(Image.new("RGBA", base.size, "white"), base).convert("RGB")
    focal = spec.focal or asset_media.focal_point(base)
    canvas = (
        base.crop(asset_media.crop_box(*base.size, focal, zone.size))
        .resize(zone.size, Image.Resampling.LANCZOS)
        .convert("RGBA")
    )
    left, top, right, bottom = zone.box
    width, height = right - left, bottom - top
    unit = min(zone.size)
    pad, bar = round(unit * PAD), round(unit * BAR)
    text_w, text_h = width - 2 * pad, round(height * HEADLINE_H) - 2 * pad
    logo = None
    if spec.logo is not None:
        logo = _image(spec.logo).convert("RGBA")
        logo.thumbnail((int(width * LOGO_W), int(height * LOGO_H)))

    if spec.template == "band":
        assert spec.colour is not None
        band_h = bar
        text = None
        if spec.headline:
            text = _headline(spec, unit, text_w, text_h, _ink(spec.colour))
            band_h = text.height + 2 * pad
        band = _solid((width, band_h), spec.colour)
        if text is not None:
            band.alpha_composite(text, ((width - text.width) // 2, pad))
        canvas.alpha_composite(band, (left, bottom - band_h))
        if logo is not None:
            canvas.alpha_composite(logo, (left, top))
    else:
        if spec.headline:
            text = _headline(spec, unit, text_w, text_h, "white")
            backing = Image.new("RGBA", (text.width + 2 * pad, text.height + 2 * pad))
            ImageDraw.Draw(backing).rounded_rectangle(
                (0, 0, backing.width - 1, backing.height - 1), radius=pad, fill=BACKING
            )
            backing.alpha_composite(text, (pad, pad))
            canvas.alpha_composite(backing, (left + (width - backing.width) // 2, top))
        floor = bottom
        if spec.colour is not None:
            canvas.alpha_composite(_solid((width, bar), spec.colour), (left, bottom - bar))
            floor -= bar + pad
        if logo is not None:
            canvas.alpha_composite(logo, (right - logo.width, floor - logo.height))
    log.info("overlay_rendered", placement=spec.placement, template=spec.template)
    return canvas.convert("RGB")


def render(spec: OverlaySpec) -> Overlaid:
    """compose() encoded as JPEG (quality 90, no metadata). CPU-bound: callers run it with
    asyncio.to_thread."""
    img = compose(spec)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return Overlaid(buf.getvalue(), img.width, img.height)
