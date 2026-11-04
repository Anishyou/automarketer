"""Text layers (FR-F2), observed through the files the provider writes before ffmpeg starts."""
# ruff: noqa: ASYNC240

import asyncio
import io
import tempfile
import time
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw

from app.providers.text.base import ProviderError
from app.providers.video.base import SlideshowSpec
from app.providers.video.ffmpeg import FfmpegSlideshowProvider

SIZES = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}
FONTS = [
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def img(color: str = "red", size: tuple[int, int] = (200, 100)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


class Control:
    async def set_progress(self, pct: int) -> None:
        return None

    async def raise_if_cancelled(self) -> None:
        return None


class _Stop(Exception):
    pass


async def overlays(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **kw: Any) -> list[Image.Image]:
    """Transparent PNGs in the render temp dir at the moment ffmpeg would start."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    found: list[Image.Image] = []

    async def fake_exec(*argv: Any, **k: Any) -> None:
        for p in sorted(tmp_path.rglob("*.png")):
            im = Image.open(p)
            im.load()
            if im.mode not in ("RGBA", "LA"):
                continue
            low = im.getchannel("A").getextrema()[0]  # one band: (min, max) numbers
            if isinstance(low, int | float) and low < 255:
                found.append(im)
        raise _Stop

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    spec = SlideshowSpec(**kw)
    with pytest.raises(_Stop):
        await FfmpegSlideshowProvider(ffmpeg="ffmpeg", ffprobe="ffprobe").render(spec, Control())
    return found


def inside_margin(im: Image.Image, aspect: str) -> bool:
    w, h = SIZES[aspect]
    assert im.size == (w, h)
    box = im.getchannel("A").getbbox()
    assert box is not None
    return box[0] >= 0.06 * w and box[1] >= 0.06 * h and box[2] <= 0.94 * w and box[3] <= 0.94 * h


@pytest.mark.parametrize("aspect", list(SIZES))
async def test_fr_f2_caption_inside_safe_margin(
    aspect: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cap = " ".join(["Wordy"] * 20)[:120]
    ims = await overlays(
        monkeypatch,
        tmp_path,
        aspect=aspect,
        scenes=[{"image": img(), "duration_s": 2.0, "caption": cap}],
    )
    assert ims
    assert all(inside_margin(i, aspect) for i in ims)


@pytest.mark.parametrize("aspect", list(SIZES))
async def test_fr_f2_title_and_end_card_inside_safe_margin(
    aspect: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ims = await overlays(
        monkeypatch,
        tmp_path,
        aspect=aspect,
        scenes=[{"image": img(), "duration_s": 2.0, "caption": None}],
        title="T" * 80,
        cta="C" * 60,
        handle="@" + "h" * 39,
        logo=img("blue", (900, 900)),
    )
    assert len(ims) >= 2
    assert all(inside_margin(i, aspect) for i in ims)


async def test_fr_f2_custom_font_changes_caption(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = next((Path(p) for p in FONTS if Path(p).exists()), None)
    if path is None:
        pytest.skip("no system TTF")
    kw: dict[str, Any] = {
        "aspect": "1:1",
        "scenes": [{"image": img(), "duration_s": 2.0, "caption": "Fresh bread daily"}],
    }
    default = (await overlays(monkeypatch, tmp_path, **kw))[0]
    custom = (await overlays(monkeypatch, tmp_path, font=path.read_bytes(), **kw))[0]
    assert default.tobytes() != custom.tobytes()


async def test_fr_f2_oversized_font_metrics_are_invalid_image(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A crafted font whose text never fits must fail fast, not loop or allocate a huge image."""

    async def boom(*a: Any, **k: Any) -> None:
        raise AssertionError("ffmpeg started")

    def huge(*a: Any, **k: Any) -> tuple[int, int, int, int]:
        return (0, 0, 10**6, 10**6)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", boom)
    monkeypatch.setattr(ImageDraw.ImageDraw, "multiline_textbbox", huge)
    spec = SlideshowSpec(
        aspect="9:16", scenes=[{"image": img(), "duration_s": 2.0, "caption": "Hi"}]
    )
    started = time.monotonic()
    with pytest.raises(ProviderError) as e:
        await FfmpegSlideshowProvider(ffmpeg="ffmpeg", ffprobe="ffprobe").render(spec, Control())
    assert e.value.code == "invalid_image"
    assert time.monotonic() - started < 5
