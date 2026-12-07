"""Overlay templates with platform safe zones (FR-E4)."""

import importlib
import io
import time
from pathlib import Path
from typing import Any, get_args

import pytest
from PIL import Image, ImageChops, ImageDraw
from pydantic import ValidationError

from app.core.errors import AppError
from app.services import asset_media
from app.services.overlay import SAFE_ZONES, OverlaySpec, Placement, compose, render

FONTS = [
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
PLACEMENTS: list[Any] = list(get_args(Placement))
TEMPLATES: list[Any] = ["band", "caption", "corner"]
GREY = (128, 128, 128)


def png(size: tuple[int, int] = (200, 100), color: Any = GREY) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def spec(placement: Any, template: Any, **kw: Any) -> OverlaySpec:
    base: dict[str, Any] = {
        "image": png(),
        "placement": placement,
        "template": template,
        "colour": "#ffd400",
    }
    if template != "corner":
        base["headline"] = "Fresh bread daily"
    base.update(kw)
    return OverlaySpec(**base)


def red_logo() -> bytes:
    im = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle((100, 100, 299, 299), fill=(255, 0, 0, 255))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def changed_bbox(out: Image.Image) -> tuple[int, int, int, int] | None:
    return ImageChops.difference(out, Image.new("RGB", out.size, GREY)).getbbox()


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("placement", PLACEMENTS)
@pytest.mark.parametrize("base", [(200, 100), (3000, 2000)])
def test_fr_e4_1_render_is_jpeg_at_canvas_size(
    placement: Any, template: Any, base: tuple[int, int]
) -> None:
    out = render(spec(placement, template, image=png(base)))
    assert asset_media.sniff(out.data) == ("image", "jpg")
    im = Image.open(io.BytesIO(out.data))
    assert im.size == tuple(SAFE_ZONES[placement].size) == (out.width, out.height)


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("placement", PLACEMENTS)
def test_fr_e4_2_overlay_stays_inside_safe_zone(placement: Any, template: Any) -> None:
    kw: dict[str, Any] = {"logo": png((900, 900), "red")}
    if template != "corner":
        kw["headline"] = " ".join(["headline"] * 40)[:80]
    out = compose(spec(placement, template, **kw))
    zone = SAFE_ZONES[placement]
    assert out.mode == "RGB" and out.size == tuple(zone.size)
    bbox = changed_bbox(out)
    assert bbox is not None
    left, top, right, bottom = zone.box
    assert bbox[0] >= left and bbox[1] >= top and bbox[2] <= right and bbox[3] <= bottom


def test_fr_e4_3_safe_zone_values() -> None:
    table = {
        "instagram_feed": ((1080, 1350), (68, 68, 68, 68)),
        "instagram_story": ((1080, 1920), (250, 64, 340, 64)),
        "instagram_reel": ((1080, 1920), (220, 120, 420, 64)),
        "facebook_feed": ((1080, 1080), (54, 54, 54, 54)),
        "facebook_story": ((1080, 1920), (250, 64, 340, 64)),
        "google_business": ((1200, 1200), (60, 60, 60, 60)),
    }
    zones: dict[Any, Any] = dict(SAFE_ZONES)
    assert set(zones) == set(table)
    for name, (size, (top, right, bottom, left)) in table.items():
        z = zones[name]
        assert tuple(z.size) == size
        assert tuple(z.box) == (left, top, size[0] - right, size[1] - bottom)


def test_fr_e4_14_headline_max_is_the_spec_limit() -> None:
    assert importlib.import_module("app.services.overlay").HEADLINE_MAX == 80
    base = {"image": png(), "placement": "instagram_feed", "template": "caption"}
    assert OverlaySpec(**base, headline="x" * 80).headline == "x" * 80
    with pytest.raises(ValidationError):
        OverlaySpec(**base, headline="x" * 81)


@pytest.mark.parametrize(
    "text",
    [
        "Fresh bread daily",
        "ABC xyz 0123456789 !\"#$%&'()*+,-./:;<=>?@[]^_`{|}~",
        "don’t “quote” it…",
        "two\nlines\tand  spaces",
    ],
)
def test_fr_e4_4_can_render_accepts_what_the_bundled_face_draws(text: str) -> None:
    assert importlib.import_module("app.services.overlay").can_render(text)


@pytest.mark.parametrize(
    "text",
    [
        "Café",
        "piñata",
        "£5 off",
        "€5 off",
        "Open late — today",
        "9–17 daily",
        "• bullet",
        "Sale \U0001f389",
        "今日セール",
        "all plain then é",
    ],
)
def test_fr_e4_4_can_render_refuses_what_it_cannot_draw(text: str) -> None:
    assert not importlib.import_module("app.services.overlay").can_render(text)


@pytest.mark.parametrize("placement", PLACEMENTS)
def test_fr_e4_4_band_ink_follows_contrast(placement: Any) -> None:
    light = compose(spec(placement, "band", colour="#ffd400"))
    dark = compose(spec(placement, "band", colour="#1a237e"))
    lbox, dbox = changed_bbox(light), changed_bbox(dark)
    assert lbox is not None and dbox is not None
    lmin: Any = light.crop(lbox).convert("L").getextrema()[0]
    dmax: Any = dark.crop(dbox).convert("L").getextrema()[1]
    assert lmin < 60
    assert dmax > 200


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("placement", ["instagram_feed", "instagram_reel", "google_business"])
def test_fr_e4_5_logo_lands_in_its_corner(placement: Any, template: Any) -> None:
    out = compose(spec(placement, template, headline=None, logo=red_logo(), colour="#0000ff"))
    left, top, right, bottom = SAFE_ZONES[placement].box
    px: Any = out.load()
    pts = [
        (x, y)
        for y in range(top, bottom)
        for x in range(left, right)
        if px[x, y][0] > 200 and px[x, y][1] < 60 and px[x, y][2] < 60
    ]
    assert pts
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    if template == "band":
        assert cx < (left + right) / 2 and cy < (top + bottom) / 2
    else:
        assert cx > (left + right) / 2 and cy > (top + bottom) / 2


def test_fr_e4_5_transparent_logo_pixels_leave_base_unchanged() -> None:
    out = compose(spec("instagram_feed", "caption", headline=None, colour=None, logo=red_logo()))
    left, top, right, bottom = SAFE_ZONES["instagram_feed"].box
    bbox = changed_bbox(out)
    assert bbox is not None
    # The logo fits 25 % x 12 % of the safe box (145 px square here) and its red square is half
    # of it, so only about 73 px change; an opaque logo would change all 145.
    side = 0.12 * (bottom - top)
    assert bbox[2] - bbox[0] < 0.6 * side
    assert bbox[3] - bbox[1] < 0.6 * side


def test_fr_e4_transparent_base_is_flattened_onto_white() -> None:
    im = Image.new("RGBA", (200, 100), (255, 0, 255, 0))  # hidden magenta under alpha 0
    ImageDraw.Draw(im).rectangle((80, 30, 119, 69), fill=(0, 160, 0, 255))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    out = compose(spec("instagram_feed", "corner", image=buf.getvalue(), colour="#000000"))
    assert out.getpixel((10, 10)) == (255, 255, 255)
    assert out.getpixel((540, 675)) == (0, 160, 0)


@pytest.mark.parametrize(
    "kw",
    [
        {"placement": "tiktok"},
        {"template": "poster"},
        {"headline": "x" * 81},
        {"colour": "ffd400"},
        {"colour": "#fff"},
        {"colour": "#gggggg"},
        {"template": "band", "colour": None},
        {"template": "corner", "headline": "Hello"},
        {"headline": None, "logo": None, "colour": None},
        {"headline": "   ", "logo": None, "colour": None},
    ],
)
def test_fr_e4_6_spec_rejects(kw: dict[str, Any]) -> None:
    base: dict[str, Any] = {
        "image": png(),
        "placement": "instagram_feed",
        "template": "caption",
        "headline": "Hi",
        "colour": "#ffd400",
    }
    base.update(kw)
    with pytest.raises(ValidationError):
        OverlaySpec(**base)


def test_fr_e4_7_bad_image_bytes() -> None:
    for field in ("image", "logo"):
        with pytest.raises(AppError) as e:
            compose(spec("instagram_feed", "caption", **{field: b"not an image at all"}))
        assert e.value.status in (415, 422)


def test_fr_e4_7_bad_font() -> None:
    with pytest.raises(AppError) as e:
        compose(spec("instagram_feed", "caption", font=b"definitely not a font"))
    assert (e.value.status, e.value.code) == (422, "invalid_font")


def test_fr_e4_7_font_with_broken_glyphs_is_invalid_font() -> None:
    path = next((Path(p) for p in FONTS if Path(p).exists()), None)
    if path is None:
        pytest.skip("no system TTF")
    font = bytearray(path.read_bytes())
    # The table directory: 12-byte header, then 16-byte records of tag, checksum, offset, length.
    for i in range(int.from_bytes(font[4:6], "big")):
        record = font[12 + 16 * i : 28 + 16 * i]
        if record[:4] == b"glyf":
            offset, length = int.from_bytes(record[8:12], "big"), int.from_bytes(record[12:], "big")
            font[offset : offset + length] = bytes([0xFF]) * length
    with pytest.raises(AppError) as e:
        compose(spec("instagram_feed", "band", font=bytes(font)))
    assert (e.value.status, e.value.code) == (422, "invalid_font")


def test_fr_e4_7_oversized_inputs() -> None:
    big = b"\0" * (asset_media.MAX_IMAGE_BYTES + 1)
    cases = (("image", "image_too_large"), ("logo", "image_too_large"), ("font", "invalid_font"))
    for field, code in cases:
        with pytest.raises(AppError) as e:
            compose(spec("instagram_feed", "caption", **{field: big}))
        assert (e.value.status, e.value.code) == (422, code)


def test_fr_e4_7_oversized_font_metrics_are_headline_too_long(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def huge(*a: Any, **k: Any) -> tuple[int, int, int, int]:
        return (0, 0, 10**6, 10**6)

    monkeypatch.setattr(ImageDraw.ImageDraw, "multiline_textbbox", huge)
    started = time.monotonic()
    with pytest.raises(AppError) as e:
        compose(spec("instagram_feed", "caption"))
    assert (e.value.status, e.value.code) == (422, "headline_too_long")
    assert time.monotonic() - started < 5


def test_fr_e4_8_custom_font_changes_pixels() -> None:
    path = next((Path(p) for p in FONTS if Path(p).exists()), None)
    if path is None:
        pytest.skip("no system TTF")
    default = compose(spec("instagram_feed", "caption"))
    custom = compose(spec("instagram_feed", "caption", font=path.read_bytes()))
    assert default.tobytes() != custom.tobytes()
