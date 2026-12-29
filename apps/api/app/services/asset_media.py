"""Pure asset media functions (FR-C1, FR-C3, NFR-S2): byte sniffing, size caps, name cleaning,
the Pillow re-encode, and the derived set (thumbnail, focal-point crops, dominant colours)."""

import io
import math
import re
import struct
from dataclasses import dataclass
from typing import Literal

from PIL import Image, ImageFilter, ImageOps

from app.core.errors import AppError

Kind = Literal["image", "video", "font"]

MIB = 1024 * 1024
MAX_IMAGE_BYTES = 25 * MIB  # images, logos and fonts
MAX_VIDEO_BYTES = 500 * MIB
MAX_PIXELS = 50_000_000

PIL_FORMATS = {"jpg": "JPEG", "png": "PNG", "gif": "GIF", "webp": "WEBP"}
STORED_EXT = {"jpg": "jpg", "png": "png", "gif": "png", "webp": "webp"}
THUMBNAIL = (512, 512)
# variant -> (aspect, the size the crop is scaled down to fit)
CROPS = {
    "1:1": ((1, 1), (1080, 1080)),
    "4:5": ((4, 5), (1080, 1350)),
    "9:16": ((9, 16), (1080, 1920)),
    "16:9": ((16, 9), (1920, 1080)),
}
VARIANTS = ("original", "thumbnail", *CROPS)

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


@dataclass(frozen=True)
class Rendition:
    variant: str
    data: bytes
    ext: str
    width: int | None
    height: int | None


@dataclass(frozen=True)
class ImageSet:
    renditions: list[Rendition]  # the original first
    focal: tuple[float, float]
    colours: list[str]


def unsupported() -> AppError:
    return AppError(
        "unsupported_media_type",
        415,
        "We can't use this file type. Upload images, videos, logos or fonts.",
    )


def sniff(data: bytes) -> tuple[Kind, str]:
    """The kind and extension from the leading bytes only; the name and Content-Type never count."""
    head = data[:64]
    if head.startswith(b"\xff\xd8\xff"):
        return "image", "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image", "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image", "webp"
    if head[4:8] == b"ftyp":
        return "video", "mov" if head[8:12] == b"qt  " else "mp4"
    if head.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in head:
        return "video", "webm"
    if head.startswith(b"wOF2"):
        return "font", "woff2"
    if head[:4] in (b"\0\x01\0\0", b"true"):
        return "font", "ttf"
    if head.startswith(b"OTTO"):
        return "font", "otf"
    raise unsupported()


def check_size(kind: Kind, size: int) -> None:
    if kind == "video":
        if size > MAX_VIDEO_BYTES:
            raise AppError("file_too_large", 413, "Too large. Videos can be up to 500 MB.")
    elif size > MAX_IMAGE_BYTES:
        raise AppError("file_too_large", 413, "Too large. Images can be up to 25 MB.")


def clean_name(raw: str) -> str:
    """A display label: no control characters, trimmed, at most 255 characters."""
    return _CONTROL.sub("", raw).strip()[:255] or "untitled"


def reencode(data: bytes, ext: str) -> tuple[bytes, str, int, int]:
    """The image decoded and saved again without metadata; GIF becomes PNG."""
    img = decode(data, ext)
    out = STORED_EXT[ext]
    return _encode(img, out), out, img.width, img.height


def process_image(data: bytes, ext: str, *, logo: bool) -> ImageSet:
    """The re-encoded original, its thumbnail and (unless a logo) the four crops, in VARIANTS
    order, plus the focal point and colours. CPU-bound: run it in a thread."""
    img = decode(data, ext)
    out = STORED_EXT[ext]
    focal = focal_point(img)
    parts = [("original", img), ("thumbnail", _fit(img, THUMBNAIL))]
    if not logo:
        for variant, (ratio, cap) in CROPS.items():
            parts.append((variant, _fit(img.crop(crop_box(*img.size, focal, ratio)), cap)))
    renditions = [Rendition(v, _encode(i, out), out, i.width, i.height) for v, i in parts]
    return ImageSet(renditions, focal, dominant_colours(img))


def focal_point(img: Image.Image) -> tuple[float, float]:
    """The edge-energy centroid as fractions of width and height; (0.5, 0.5) with no edges."""
    grey = img.convert("L")
    grey.thumbnail((256, 256))
    # FIND_EDGES leaves the 1 px border unfiltered, so it is cut off.
    border = (1, 1, max(1, grey.width - 1), max(1, grey.height - 1))
    edges = grey.filter(ImageFilter.FIND_EDGES).crop(border)
    w = edges.width
    total = sx = sy = 0
    for i, v in enumerate(edges.tobytes()):  # mode L: one byte per pixel
        if v:
            total += v
            sx += v * (i % w)
            sy += v * (i // w)
    if not total:
        return 0.5, 0.5
    # +1.5: the pixel centre, plus the cropped border.
    return (sx / total + 1.5) / grey.width, (sy / total + 1.5) / grey.height


def dominant_colours(img: Image.Image) -> list[str]:
    """Up to 5 #rrggbb colours, most pixels first."""
    small = img.convert("RGB")
    small.thumbnail((64, 64), Image.Resampling.NEAREST)  # NEAREST: no blended edge colours
    quantised = small.quantize(5)
    palette = quantised.getpalette() or []
    counts = quantised.histogram()  # pixels per palette index
    used = sorted((i for i, n in enumerate(counts) if n), key=lambda i: -counts[i])
    return ["#{:02x}{:02x}{:02x}".format(*palette[3 * i : 3 * i + 3]) for i in used]


def crop_box(
    width: int, height: int, focal: tuple[float, float], ratio: tuple[int, int]
) -> tuple[int, int, int, int]:
    """The largest window of aspect ratio[0]:ratio[1], centred on focal and clamped inside."""
    aw, ah = ratio
    if width * ah >= height * aw:
        cw, ch = round(height * aw / ah), height
    else:
        cw, ch = width, round(width * ah / aw)
    left = min(max(round(focal[0] * width - cw / 2), 0), width - cw)
    top = min(max(round(focal[1] * height - ch / 2), 0), height - ch)
    return left, top, left + cw, top + ch


def decode(data: bytes, ext: str) -> Image.Image:
    """Frame 0, size-checked before any pixel decode, EXIF-oriented, with no metadata left."""
    # IHDR is always PNG's first chunk: the cap holds even when Pillow can't identify the rest.
    if ext == "png" and len(data) >= 24 and data[12:16] == b"IHDR":
        width, height = struct.unpack(">II", data[16:24])
        if width * height > MAX_PIXELS:
            raise _too_large()
    try:
        with Image.open(io.BytesIO(data), formats=[PIL_FORMATS[ext]]) as src:
            if src.width * src.height > MAX_PIXELS:
                raise _too_large()
            src.load()
            img = ImageOps.exif_transpose(src)
    except Image.DecompressionBombError:
        raise _too_large() from None  # Pillow's own cap (2 x 89 MP) fires inside open()
    except (OSError, ValueError, SyntaxError):
        raise AppError("invalid_image", 422, "We couldn't read this image.") from None
    img = img.convert("RGBA" if img.has_transparency_data else "RGB")
    img.info = {}  # EXIF, XMP, ICC, text chunks: savers fall back to info for some of them
    return img


def fit_image(
    data: bytes, ext: str, *, ratio: tuple[float, float] | None, max_bytes: int | None
) -> Rendition:
    """FR-H5: the image as a JPEG a platform takes: transparent parts on white, cropped around the
    centre to an aspect (width / height) within `ratio`, and made smaller until it is at most
    `max_bytes`. CPU-bound: run it in a thread."""
    img = decode(data, ext)
    if img.mode == "RGBA":
        img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img)
    img = img.convert("RGB")
    if ratio is not None:
        w, h = img.size
        low, high = ratio
        # Rounded towards the inside, so the result never misses the limit by a pixel.
        if w / h < low:
            h = max(1, math.floor(w / low))
        elif w / h > high:
            w = max(1, math.floor(h * high))
        left, top = (img.width - w) // 2, (img.height - h) // 2
        img = img.crop((left, top, left + w, top + h))
    out = _encode(img, "jpg")
    while max_bytes is not None and len(out) > max_bytes and min(img.size) > 1:
        img = img.resize((max(1, img.width * 4 // 5), max(1, img.height * 4 // 5)))
        out = _encode(img, "jpg")
    return Rendition("fit", out, "jpg", img.width, img.height)


def _encode(img: Image.Image, ext: str) -> bytes:
    buf = io.BytesIO()
    if ext == "jpg":
        img.convert("RGB").save(buf, "JPEG", quality=90)
    else:
        img.save(buf, PIL_FORMATS[ext])
    return buf.getvalue()


def _fit(img: Image.Image, box: tuple[int, int]) -> Image.Image:
    """A copy scaled down (never up) to fit box, aspect kept."""
    copy = img.copy()
    copy.thumbnail(box)
    return copy


def _too_large() -> AppError:
    return AppError("image_too_large", 422, "This image is too large. Use one up to 50 megapixels.")
