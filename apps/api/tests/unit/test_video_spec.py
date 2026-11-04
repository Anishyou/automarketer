import asyncio
import io
import struct
import zlib
from typing import Any

import pytest
from PIL import Image
from pydantic import ValidationError

from app.providers.text.base import ProviderError
from app.providers.video.base import RenderControl, SlideshowSpec
from app.providers.video.fake import FakeVideoProvider
from app.providers.video.ffmpeg import FfmpegSlideshowProvider
from app.workers.queue import JobContext


def png(color: str = "red", size: tuple[int, int] = (64, 64)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def scene(d: float = 2.0, caption: str | None = None) -> dict[str, Any]:
    return {"image": png(), "duration_s": d, "caption": caption}


def spec(**kw: Any) -> SlideshowSpec:
    kw.setdefault("aspect", "9:16")
    kw.setdefault("scenes", [scene()])
    return SlideshowSpec(**kw)


class Control:
    def __init__(self) -> None:
        self.progress: list[int] = []

    async def set_progress(self, pct: int) -> None:
        self.progress.append(pct)

    async def raise_if_cancelled(self) -> None:
        return None


class TestFrF1Spec:
    def test_fr_f1_rejects_zero_scenes(self) -> None:
        with pytest.raises(ValidationError):
            spec(scenes=[])

    @pytest.mark.parametrize("d", [1.4, 4.1])
    def test_fr_f1_rejects_scene_duration_out_of_range(self, d: float) -> None:
        with pytest.raises(ValidationError):
            spec(scenes=[scene(d)])

    def test_fr_f1_rejects_total_over_60s(self) -> None:
        with pytest.raises(ValidationError):
            spec(scenes=[scene(4.0) for _ in range(20)])

    def test_fr_f1_rejects_caption_of_121_chars(self) -> None:
        with pytest.raises(ValidationError):
            spec(scenes=[scene(2.0, "a" * 121)])
        spec(scenes=[scene(2.0, "a" * 120)])

    def test_fr_f1_expected_duration(self) -> None:
        s = spec(scenes=[scene(2.0) for _ in range(3)], title="T", cta="Buy")
        assert s.expected_duration_s == pytest.approx(9.0)


@pytest.mark.parametrize(
    ("aspect", "size"), [("9:16", (1080, 1920)), ("1:1", (1080, 1080)), ("16:9", (1920, 1080))]
)
async def test_fr_f1_fake_provider_metadata(
    aspect: str, size: tuple[int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def boom(*a: Any, **k: Any) -> None:
        raise AssertionError("subprocess started")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", boom)
    s = spec(aspect=aspect, scenes=[scene(), scene()], title="T")
    c = Control()
    out = await FakeVideoProvider().render(s, c)
    assert (out.width, out.height) == size
    assert out.codec == "h264"
    assert out.fps == 30
    assert out.duration_s == s.expected_duration_s
    assert c.progress == [100]


class _Stop(Exception):
    pass


async def test_fr_f1_command_is_argv_without_user_text(monkeypatch: pytest.MonkeyPatch) -> None:
    s = spec(
        scenes=[scene(2.0, "CAPTIONXYZ"), scene(2.0)],
        title="TITLEXYZ",
        cta="CTAXYZ",
        handle="@HANDLEXYZ",
    )
    seen: list[list[Any]] = []

    async def fake_exec(*argv: Any, **k: Any) -> None:
        seen.append(list(argv))
        raise _Stop

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    with pytest.raises(_Stop):
        await FfmpegSlideshowProvider(ffmpeg="ffmpeg", ffprobe="ffprobe").render(s, Control())
    argv = [str(a) for a in seen[0]]
    joined = " ".join(argv)
    for needle in ("-movflags", "+faststart", "-an", "libx264", "zoompan", "xfade"):
        assert needle in joined
    for text in ("CAPTIONXYZ", "TITLEXYZ", "CTAXYZ", "HANDLEXYZ"):
        assert text not in joined


def _png_header(w: int, h: int) -> bytes:
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")


def _gif() -> bytes:
    buf = io.BytesIO()
    Image.new("P", (8, 8)).save(buf, "GIF")
    return buf.getvalue()


@pytest.mark.parametrize(
    "bad", [b"not an image", _gif(), _png_header(10_000, 10_000)], ids=["junk", "gif", "huge"]
)
async def test_fr_f1_bad_scene_image_is_invalid_image(
    bad: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def boom(*a: Any, **k: Any) -> None:
        raise AssertionError("ffmpeg started")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", boom)
    s = spec(scenes=[{"image": bad, "duration_s": 2.0, "caption": None}])
    with pytest.raises(ProviderError) as e:
        await FfmpegSlideshowProvider(ffmpeg="ffmpeg", ffprobe="ffprobe").render(s, Control())
    assert e.value.code == "invalid_image"
    assert not e.value.retryable


async def test_fr_f1_bad_font_is_invalid_image(monkeypatch: pytest.MonkeyPatch) -> None:
    async def boom(*a: Any, **k: Any) -> None:
        raise AssertionError("ffmpeg started")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", boom)
    s = spec(scenes=[scene(2.0, "hello")], font=b"not a font")
    with pytest.raises(ProviderError) as e:
        await FfmpegSlideshowProvider(ffmpeg="ffmpeg", ffprobe="ffprobe").render(s, Control())
    assert e.value.code == "invalid_image"


def test_fr_f8_job_context_satisfies_render_control() -> None:
    # mypy checks the structural fit: a JobContext instance is accepted as a RenderControl.
    def accept(ctx: JobContext) -> RenderControl:
        return ctx

    assert callable(accept)
