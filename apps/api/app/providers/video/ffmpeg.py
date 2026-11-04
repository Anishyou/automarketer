"""FfmpegSlideshowProvider (FR-F1, FR-F2, FR-F8): Pillow text layers, ffmpeg encode, ffprobe check.

User text is only ever drawn into PNGs by Pillow; ffmpeg reads files this module wrote and its
argv and filtergraph hold nothing but numbers and temp file names.
"""

import asyncio
import contextlib
import io
import itertools
import json
import math
import shutil
import tempfile
import time
from asyncio.subprocess import DEVNULL, PIPE, Process
from pathlib import Path
from typing import Any

import imageio_ffmpeg  # type: ignore[import-untyped]
import structlog
from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.providers.text.base import ProviderError
from app.providers.video.base import (
    FPS,
    SIZES,
    XFADE_S,
    RenderControl,
    RenderedVideo,
    SlideshowSpec,
    VideoProvider,
)

log = structlog.get_logger()

MAX_INPUT_BYTES = 25 * 1024 * 1024
MAX_PIXELS = 40_000_000
FORMATS = ["JPEG", "PNG", "WEBP"]
ZOOM = 0.10  # Ken Burns: zoom in by about 10 % over a scene
MARGIN = 0.08  # text layers stay this far from every edge (FR-F2 asks for at least 6 %)
# Sizes relative to the frame's shorter side; the logo's is relative to the usable height.
CAPTION_PX, TITLE_PX, CTA_PX, HANDLE_PX, LOGO_H = 0.045, 0.085, 0.065, 0.04, 0.35
STDERR_TAIL = 1000
SHRINK_STEPS = 30  # 0.9**30 is about 4 % of the starting text size

Font = ImageFont.FreeTypeFont | ImageFont.ImageFont


def _invalid() -> ProviderError:
    return ProviderError("invalid_image", retryable=False)


def _decode(data: bytes, size: tuple[int, int]) -> Image.Image:
    """Decodes untrusted JPEG/PNG/WebP bytes, checking size and pixel count before load()."""
    if len(data) > MAX_INPUT_BYTES:
        raise _invalid()
    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as im:
            if im.width * im.height > MAX_PIXELS:
                raise _invalid()
            im.draft("RGB", size)  # JPEG only: decode at a reduced scale that still covers size
            im.load()
            return ImageOps.exif_transpose(im)
    except Exception:  # every decoder failure (incl. DecompressionBombError) is a bad input
        raise _invalid() from None


def _font(font: bytes | None, px: int) -> Font:
    if font is None:
        return ImageFont.load_default(size=px)
    return ImageFont.truetype(io.BytesIO(font), px)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: Font, width: int) -> str:
    """Greedy word wrap; a word wider than the line is broken between characters."""
    lines: list[str] = []
    line = ""
    for word in text.split():
        joined = f"{line} {word}" if line else word
        if draw.textlength(joined, font=font) <= width:
            line = joined
            continue
        if line:
            lines.append(line)
        line = ""
        for ch in word:
            if line and draw.textlength(line + ch, font=font) > width:
                lines.append(line)
                line = ""
            line += ch
    if line:
        lines.append(line)
    return "\n".join(lines)


def _text_image(text: str, font: Font, width: int, height: int) -> Image.Image | None:
    """The wrapped text on a tight transparent image, or None when it exceeds width x height."""
    draw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    wrapped = _wrap(draw, text, font, width)
    left, top, right, bottom = draw.multiline_textbbox((0, 0), wrapped, font=font, align="center")
    box = (max(1, math.ceil(right - left)), max(1, math.ceil(bottom - top)))
    if box[0] > width or box[1] > height:  # checked before allocating: font metrics are untrusted
        return None
    im = Image.new("RGBA", box, (0, 0, 0, 0))
    ImageDraw.Draw(im).multiline_text(
        (-left, -top), wrapped, font=font, fill="white", align="center"
    )
    return im


def _layer(
    size: tuple[int, int],
    blocks: list[tuple[str | Image.Image, float]],
    font: bytes | None,
    *,
    caption: bool,
) -> Image.Image:
    """A full-frame transparent PNG with the blocks stacked and centred inside the margin.

    Captions sit at the bottom on a dark backing; cards are centred. Everything shrinks until
    the stack fits; a font whose text still doesn't fit after SHRINK_STEPS is invalid input.
    """
    w, h = size
    unit = min(w, h)
    pad = round(unit * 0.02) if caption else 0
    max_w = int(w * (1 - 2 * MARGIN)) - 2 * pad
    max_h = int(h * (1 - 2 * MARGIN)) - 2 * pad
    gap = round(unit * 0.03)
    for step in range(SHRINK_STEPS):
        scale = 0.9**step
        parts: list[Image.Image | None] = []
        for value, rel in blocks:
            if isinstance(value, Image.Image):
                logo = value.copy()
                logo.thumbnail((max_w, max(1, int(max_h * rel * scale))))
                parts.append(logo)
            else:
                px = max(1, round(unit * rel * scale))
                parts.append(_text_image(value, _font(font, px), max_w, max_h))
        fitted = [p for p in parts if p is not None]
        stack_h = sum(p.height for p in fitted) + gap * (len(fitted) - 1)
        if len(fitted) == len(parts) and stack_h <= max_h:
            break
    else:
        raise _invalid()
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    top = h - round(h * MARGIN) - pad - stack_h if caption else (h - stack_h) // 2
    if caption:
        half = max(p.width for p in fitted) // 2
        box = (w // 2 - half - pad, top - pad, w // 2 + half + pad, top + stack_h + pad)
        ImageDraw.Draw(layer).rounded_rectangle(box, radius=pad, fill=(0, 0, 0, 150))
    for part in fitted:
        layer.alpha_composite(part.convert("RGBA"), ((w - part.width) // 2, top))
        top += part.height + gap
    return layer


def _save(im: Image.Image, path: Path) -> Path:
    im.save(path, "PNG", compress_level=1)
    return path


def _prepare(spec: SlideshowSpec, root: Path) -> list[str]:
    """Writes every input PNG into root and returns ffmpeg's arguments (without the binary)."""
    size = w, h = SIZES[spec.aspect]
    if spec.font is not None:
        if len(spec.font) > MAX_INPUT_BYTES:
            raise _invalid()
        try:
            _font(spec.font, 12)
        except Exception:
            raise _invalid() from None
    inputs: list[Path] = []

    def add(im: Image.Image, name: str) -> int:
        inputs.append(_save(im, root / f"{name}.png"))
        return len(inputs) - 1

    # Frame counts come from rounded cumulative times, so the total stays within 1/60 s.
    ends, total = [], 0.0
    for d in spec.segment_durations:
        total += d
        ends.append(round(total * FPS))
    frames = [end - start for start, end in itertools.pairwise([0, *ends])]

    graph: list[str] = []
    labels: list[str] = []

    def card(blocks: list[tuple[str | Image.Image, float]], name: str) -> None:
        k = len(labels)
        i = add(_layer(size, blocks, spec.font, caption=False), name)
        graph.append(
            f"color=c=black:s={w}x{h}:r={FPS}:d={frames[k] / FPS}[b{k}];"
            f"[b{k}][{i}:v]overlay=0:0,format=yuv420p,setsar=1[s{k}]"
        )
        labels.append(f"[s{k}]")

    if spec.title:
        card([(spec.title, TITLE_PX)], "title")
    for n, scene in enumerate(spec.scenes):
        k = len(labels)
        photo = ImageOps.fit(
            _decode(scene.image, size).convert("RGB"), size, Image.Resampling.LANCZOS
        )
        i = add(photo, f"scene{n}")
        zoom = (
            f"[{i}:v]zoompan=z=1+{ZOOM}*on/{frames[k]}:x=iw/2-iw/zoom/2:y=ih/2-ih/zoom/2"
            f":d={frames[k]}:s={w}x{h}:fps={FPS}"
        )
        if scene.caption:
            c = add(
                _layer(size, [(scene.caption, CAPTION_PX)], spec.font, caption=True), f"caption{n}"
            )
            zoom += f"[z{k}];[z{k}][{c}:v]overlay=0:0"
        graph.append(f"{zoom},format=yuv420p,setsar=1[s{k}]")
        labels.append(f"[s{k}]")
    if spec.has_end_card:
        blocks: list[tuple[str | Image.Image, float]] = []
        if spec.logo:
            blocks.append((_decode(spec.logo, size).convert("RGBA"), LOGO_H))
        blocks += [
            (text, px) for text, px in ((spec.cta, CTA_PX), (spec.handle, HANDLE_PX)) if text
        ]
        card(blocks, "end")

    out = labels[0]
    for k in range(1, len(labels)):
        offset = (ends[k - 1] - k * round(XFADE_S * FPS)) / FPS
        graph.append(
            f"{out}{labels[k]}xfade=transition=fade:duration={XFADE_S}:offset={offset}[x{k}]"
        )
        out = f"[x{k}]"

    return [
        "-nostdin",
        "-y",
        "-progress",
        "pipe:1",
        "-nostats",
        *(arg for path in inputs for arg in ("-i", str(path))),
        "-filter_complex",
        ";".join(graph),
        "-map",
        out,
        "-r",
        str(FPS),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-an",
        str(root / "out.mp4"),
    ]


async def _watch(proc: Process, control: RenderControl, expected_s: float) -> None:
    """Reports -progress as 0..99 and checks for cancel at least once a second until EOF."""
    assert proc.stdout is not None
    loop = asyncio.get_running_loop()
    next_check, last = 0.0, -1
    while True:
        if loop.time() >= next_check:
            await control.raise_if_cancelled()
            next_check = loop.time() + 0.5
        try:
            line = await asyncio.wait_for(proc.stdout.readline(), 0.5)
        except TimeoutError:
            continue
        if not line:
            return
        key, _, value = line.decode(errors="replace").strip().partition("=")
        # out_time_ms is in microseconds too (a long-standing ffmpeg quirk).
        if key in ("out_time_us", "out_time_ms") and value.isdigit():
            pct = min(99, int(int(value) / 1e6 / expected_s * 100))
            if pct > last:
                last = pct
                await control.set_progress(pct)


def _verify(stdout: bytes, spec: SlideshowSpec) -> None:
    width, height = SIZES[spec.aspect]
    try:
        info: dict[str, Any] = json.loads(stdout)
        streams = info["streams"]
        ok = len(streams) == 1 and all(
            (
                streams[0]["codec_type"] == "video",
                streams[0]["codec_name"] == "h264",
                (streams[0]["width"], streams[0]["height"]) == (width, height),
                streams[0]["pix_fmt"] == "yuv420p",
                streams[0]["r_frame_rate"] == f"{FPS}/1",
                abs(float(info["format"]["duration"]) - spec.expected_duration_s) <= 0.1,
            )
        )
    except (ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        raise ProviderError("output_invalid", retryable=False)


async def _spawn(procs: list[Process], code: str, *argv: str, **kw: Any) -> Process:
    """Starts a process and records it in procs, even when a cancel or timeout lands mid-spawn."""
    spawn = asyncio.ensure_future(asyncio.create_subprocess_exec(*argv, stdin=DEVNULL, **kw))
    try:
        proc = await asyncio.shield(spawn)
    except asyncio.CancelledError:
        with contextlib.suppress(Exception):  # a failed spawn has nothing left to kill
            procs.append(await spawn)
        raise
    except OSError:
        raise ProviderError(code, retryable=False) from None
    procs.append(proc)
    return proc


async def _stop(procs: list[Process]) -> None:
    for proc in procs:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()


class FfmpegSlideshowProvider(VideoProvider):
    def __init__(
        self, ffmpeg: str | None = None, ffprobe: str | None = None, timeout_s: float = 600
    ) -> None:
        self.ffmpeg: str = ffmpeg or imageio_ffmpeg.get_ffmpeg_exe()
        self.ffprobe = ffprobe or shutil.which("ffprobe")
        self.timeout_s = timeout_s

    async def render(self, spec: SlideshowSpec, control: RenderControl) -> RenderedVideo:
        if self.ffprobe is None:
            raise ProviderError("ffprobe_not_found", retryable=False)
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="automarketer-render-") as tmp:
            root = Path(tmp)
            # shortcut: Pillow prep runs on the event loop (JPEGs decode via draft()); move it to
            # a thread if worker heartbeats ever lag behind long renders.
            args = _prepare(spec, root)
            await control.raise_if_cancelled()
            procs: list[Process] = []
            try:
                async with asyncio.timeout(self.timeout_s):
                    data = await self._encode(spec, control, root, args, procs)
            except BaseException as exc:
                await _stop(procs)
                code = "render_timeout" if isinstance(exc, TimeoutError) else None
                code = code or (exc.code if isinstance(exc, ProviderError) else None)
                if code:
                    stderr = root / "ffmpeg.log"
                    log.warning(
                        "video_render_failed",
                        code=code,
                        returncode=procs[0].returncode if procs else None,
                        stderr=stderr.read_text(errors="replace")[-STDERR_TAIL:]
                        if stderr.exists()
                        else "",
                    )
                if isinstance(exc, TimeoutError):
                    raise ProviderError("render_timeout", retryable=False) from None
                raise
        await control.set_progress(100)
        width, height = SIZES[spec.aspect]
        log.info(
            "video_rendered",
            scenes=len(spec.scenes),
            duration_s=spec.expected_duration_s,
            elapsed_ms=round((time.monotonic() - started) * 1000),
        )
        return RenderedVideo(data, width, height, spec.expected_duration_s, FPS, "h264")

    async def _encode(
        self,
        spec: SlideshowSpec,
        control: RenderControl,
        root: Path,
        args: list[str],
        procs: list[Process],
    ) -> bytes:
        assert self.ffprobe is not None
        with (root / "ffmpeg.log").open("wb") as stderr:
            proc = await _spawn(
                procs, "ffmpeg_failed", self.ffmpeg, *args, stdout=PIPE, stderr=stderr
            )
            await _watch(proc, control, spec.expected_duration_s)
            if await proc.wait() != 0:
                raise ProviderError("ffmpeg_failed", retryable=False)
        out = root / "out.mp4"
        probe = await _spawn(
            procs,
            "ffprobe_not_found",
            self.ffprobe,
            *("-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(out)),
            stdout=PIPE,
            stderr=DEVNULL,
        )
        stdout, _ = await probe.communicate()
        _verify(stdout if probe.returncode == 0 else b"", spec)
        return out.read_bytes()
