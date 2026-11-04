# ruff: noqa: S603, S607, ASYNC240
import asyncio
import io
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import imageio_ffmpeg  # type: ignore[import-untyped]
import pytest
from PIL import Image, ImageChops, ImageStat

from app.providers.text.base import ProviderError
from app.providers.video.base import SlideshowSpec
from app.providers.video.ffmpeg import FfmpegSlideshowProvider
from app.workers.queue import JobCancelled

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
needs_ffprobe = pytest.mark.skipif(shutil.which("ffprobe") is None, reason="ffprobe not installed")
SIZES = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}


def img(color: Any = "red", size: tuple[int, int] = (320, 240)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def textured() -> bytes:
    buf = io.BytesIO()
    Image.effect_noise((320, 240), 80).convert("RGB").save(buf, "PNG")
    return buf.getvalue()


def sc(image: bytes, d: float = 1.5, caption: str | None = None) -> dict[str, Any]:
    return {"image": image, "duration_s": d, "caption": caption}


class Control:
    def __init__(self) -> None:
        self.progress: list[int] = []

    async def set_progress(self, pct: int) -> None:
        self.progress.append(pct)

    async def raise_if_cancelled(self) -> None:
        return None


def probe(path: Path) -> dict[str, Any]:
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            "-show_format",
            str(path),
        ],
        capture_output=True,
        check=True,
        text=True,
    ).stdout
    return json.loads(out)  # type: ignore[no-any-return]


def top_boxes(data: bytes) -> list[bytes]:
    boxes, i = [], 0
    while i + 8 <= len(data):
        size = int.from_bytes(data[i : i + 4], "big")
        boxes.append(data[i + 4 : i + 8])
        i += size or len(data)
    return boxes


@needs_ffprobe
@pytest.mark.parametrize("aspect", list(SIZES))
async def test_fr_f1_end_to_end_render(aspect: str, tmp_path: Path) -> None:
    spec = SlideshowSpec(
        aspect=aspect,
        scenes=[sc(img("red"), caption="Hello"), sc(img("blue"), caption="World")],
        title="Title",
        cta="Buy now",
        handle="@brand",
        logo=img("green", (100, 100)),
    )
    control = Control()
    out = await FfmpegSlideshowProvider().render(spec, control)
    f = tmp_path / "o.mp4"
    f.write_bytes(out.data)
    info = probe(f)
    assert len(info["streams"]) == 1
    s = info["streams"][0]
    assert s["codec_type"] == "video" and s["codec_name"] == "h264"
    assert (s["width"], s["height"]) == SIZES[aspect]
    assert s["pix_fmt"] == "yuv420p" and s["r_frame_rate"] == "30/1"
    assert abs(float(info["format"]["duration"]) - spec.expected_duration_s) <= 0.1
    boxes = top_boxes(out.data)
    assert boxes.index(b"moov") < boxes.index(b"mdat")
    # FR-F8 progress
    p = control.progress
    assert p == sorted(p) and all(isinstance(v, int) and 0 <= v <= 100 for v in p)
    assert any(0 < v < 100 for v in p) and p[-1] == 100


def frame(video: Path, t: float, out: Path) -> Image.Image:
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1", str(out)],
        check=True,
    )
    return Image.open(out).convert("RGB")


@needs_ffprobe
async def test_fr_f1_ken_burns_and_crossfade_visible(tmp_path: Path) -> None:
    p = FfmpegSlideshowProvider()
    kb = await p.render(SlideshowSpec(aspect="1:1", scenes=[sc(textured(), 2.0)]), Control())
    (tmp_path / "a.mp4").write_bytes(kb.data)
    d = ImageChops.difference(
        frame(tmp_path / "a.mp4", 0.2, tmp_path / "1.png"),
        frame(tmp_path / "a.mp4", 1.2, tmp_path / "2.png"),
    )
    assert sum(ImageStat.Stat(d).mean) / 3 > 1.0

    xf = await p.render(
        SlideshowSpec(aspect="1:1", scenes=[sc(img("red"), 2.0), sc(img("blue"), 2.0)]), Control()
    )
    (tmp_path / "b.mp4").write_bytes(xf.data)
    mid = frame(tmp_path / "b.mp4", 1.75, tmp_path / "3.png")
    r, _, b = ImageStat.Stat(mid).mean
    assert r > 30 and b > 30


class Cancelling:
    def __init__(self) -> None:
        self.progressed = False
        self.at = 0.0

    async def set_progress(self, pct: int) -> None:
        if not self.progressed:
            self.progressed = True
            self.at = asyncio.get_running_loop().time()

    async def raise_if_cancelled(self) -> None:
        if self.progressed:
            raise JobCancelled


def long_spec() -> SlideshowSpec:
    return SlideshowSpec(aspect="16:9", scenes=[sc(img(), 4.0) for _ in range(11)])


def track_procs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[Any]:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    procs: list[Any] = []
    real = asyncio.create_subprocess_exec

    async def spy(*a: Any, **k: Any) -> Any:
        p = await real(*a, **k)
        procs.append(p)
        return p

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    return procs


async def test_fr_f8_cancel_kills_ffmpeg_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    procs = track_procs(monkeypatch, tmp_path)
    c = Cancelling()
    prov = FfmpegSlideshowProvider(ffmpeg=FFMPEG, ffprobe="/nonexistent/ffprobe")
    with pytest.raises(JobCancelled):
        await prov.render(long_spec(), c)
    assert asyncio.get_running_loop().time() - c.at < 3
    assert procs
    assert all(p.returncode is not None for p in procs)
    assert list(tmp_path.iterdir()) == []


async def test_fr_f8_timeout(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    procs = track_procs(monkeypatch, tmp_path)
    prov = FfmpegSlideshowProvider(ffmpeg=FFMPEG, ffprobe="/nonexistent/ffprobe", timeout_s=1)
    with pytest.raises(ProviderError) as e:
        await prov.render(long_spec(), Control())
    assert e.value.code == "render_timeout"
    assert procs
    assert all(p.returncode is not None for p in procs)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("exe", [sys.executable, "/nonexistent/ffmpeg"], ids=["python", "missing"])
async def test_fr_f8_ffmpeg_failure(
    exe: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    track_procs(monkeypatch, tmp_path)
    spec = SlideshowSpec(aspect="1:1", scenes=[sc(img())])
    with pytest.raises(ProviderError) as e:
        await FfmpegSlideshowProvider(ffmpeg=exe, ffprobe="ffprobe").render(spec, Control())
    assert e.value.code == "ffmpeg_failed"
    assert list(tmp_path.iterdir()) == []


async def test_fr_f8_ffprobe_missing_before_any_subprocess(monkeypatch: pytest.MonkeyPatch) -> None:
    async def boom(*a: Any, **k: Any) -> None:
        raise AssertionError("subprocess started")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", boom)
    monkeypatch.setattr(shutil, "which", lambda *a, **k: None)
    spec = SlideshowSpec(aspect="1:1", scenes=[sc(img())])
    with pytest.raises(ProviderError) as e:
        await FfmpegSlideshowProvider(ffmpeg=FFMPEG).render(spec, Control())
    assert e.value.code == "ffprobe_not_found"
