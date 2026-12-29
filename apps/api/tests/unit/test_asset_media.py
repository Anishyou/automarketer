"""Pure asset media functions (FR-C1, FR-C3, NFR-S2). Assumed API of app.services.asset_media:
sniff(data) -> (kind, ext); check_size(kind, size); clean_name(raw) -> str;
reencode(data, ext) -> (bytes, ext, width, height); focal_point(img) -> (x, y);
dominant_colours(img) -> list[str]; crop_box(width, height, focal, ratio) -> (l, t, r, b)."""

import importlib
import io
import struct
import zlib
from typing import Any

import pytest
from PIL import Image, ImageFile

from app.core.errors import AppError

MIB = 1024 * 1024


def media() -> Any:
    return importlib.import_module("app.services.asset_media")


def png_bytes(w: int = 4, h: int = 4) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "red").save(buf, "PNG")
    return buf.getvalue()


class TestFR_C1:
    @pytest.mark.parametrize(
        ("data", "kind", "ext"),
        [
            (b"\xff\xd8\xff\xe0" + b"\0" * 20, "image", "jpg"),
            (b"\x89PNG\r\n\x1a\n" + b"\0" * 20, "image", "png"),
            (b"GIF87a" + b"\0" * 20, "image", "gif"),
            (b"GIF89a" + b"\0" * 20, "image", "gif"),
            (b"RIFF\0\0\0\0WEBPVP8 ", "image", "webp"),
            (b"\0\0\0\x18ftypisom" + b"\0" * 20, "video", "mp4"),
            (b"\0\0\0\x14ftypqt  " + b"\0" * 20, "video", "mov"),
            (b"\x1a\x45\xdf\xa3" + b"\0" * 10 + b"\x42\x82webm" + b"\0" * 20, "video", "webm"),
            (b"wOF2" + b"\0" * 20, "font", "woff2"),
            (b"\0\x01\0\0" + b"\0" * 20, "font", "ttf"),
            (b"true" + b"\0" * 20, "font", "ttf"),
            (b"OTTO" + b"\0" * 20, "font", "otf"),
        ],
    )
    def test_fr_c1_1_sniffs_each_magic(self, data: bytes, kind: str, ext: str) -> None:
        got_kind, got_ext = media().sniff(data)
        assert got_ext == ext
        assert got_kind in (kind, "logo") if kind == "image" else got_kind == kind

    @pytest.mark.parametrize("data", [b"\xff\xd8\xff"[:3] and b"abc", b"<html></html>", b""])
    def test_fr_c1_1_unknown_bytes_are_415(self, data: bytes) -> None:
        with pytest.raises(AppError) as exc:
            media().sniff(data)
        assert exc.value.status == 415
        assert exc.value.code == "unsupported_media_type"

    def test_fr_c1_3_size_check_uses_sniffed_kind(self) -> None:
        with pytest.raises(AppError) as exc:
            media().check_size("image", 25 * MIB + 1)
        assert (exc.value.status, exc.value.code) == (413, "file_too_large")
        assert exc.value.message == "Too large. Images can be up to 25 MB."
        media().check_size("image", 25 * MIB)
        media().check_size("video", 25 * MIB + 1)
        with pytest.raises(AppError) as exc:
            media().check_size("video", 500 * MIB + 1)
        assert exc.value.message == "Too large. Videos can be up to 500 MB."

    def test_fr_c1_3_pixel_cap_refuses_before_decode(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def ihdr(w: int, h: int) -> bytes:
            body = b"IHDR" + struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
            return struct.pack(">I", 13) + body + struct.pack(">I", zlib.crc32(body))

        data = b"\x89PNG\r\n\x1a\n" + ihdr(20000, 20000)

        def boom(*a: Any, **k: Any) -> None:
            raise AssertionError("pixels were decoded")

        monkeypatch.setattr(ImageFile.ImageFile, "load", boom)
        with pytest.raises(AppError) as exc:
            media().reencode(data, "png")
        assert (exc.value.status, exc.value.code) == (422, "image_too_large")

    def test_fr_c1_3_truncated_jpeg_is_invalid_image(self) -> None:
        buf = io.BytesIO()
        Image.effect_noise((200, 200), 80).convert("RGB").save(buf, "JPEG")
        with pytest.raises(AppError) as exc:
            media().reencode(buf.getvalue()[: len(buf.getvalue()) // 2], "jpg")
        assert (exc.value.status, exc.value.code) == (422, "invalid_image")

    def test_fr_c1_2_gif_is_stored_as_png(self) -> None:
        buf = io.BytesIO()
        Image.new("P", (5, 5)).save(buf, "GIF")
        data, ext, w, h = media().reencode(buf.getvalue(), "gif")
        assert (ext, w, h) == ("png", 5, 5)
        assert data.startswith(b"\x89PNG")

    def test_fr_c1_5_clean_name(self) -> None:
        clean = media().clean_name
        assert clean("x\x00.png") == "x.png"
        assert clean("a\x07\nb\r.png") == "ab.png"
        assert clean("  \x00 ") == "untitled"
        assert clean("") == "untitled"
        assert len(clean("a" * 400)) == 255
        assert clean("../../etc/passwd")  # kept as a label only; never part of a key


class TestFR_C3:
    def _square_image(self) -> Image.Image:
        img = Image.new("RGB", (1600, 800), "white")
        img.paste(Image.new("RGB", (100, 100), "black"), (100, 350))
        return img

    def test_fr_c3_7_focal_point_follows_edges_and_crop_contains_it(self) -> None:
        x, y = media().focal_point(self._square_image())
        assert x < 0.2
        left, top, right, bottom = media().crop_box(1600, 800, (x, y), (1, 1))
        assert left == 0
        assert right - left == bottom - top == 800
        assert left <= 100 and right >= 200

    def test_fr_c3_7_flat_image_is_centred(self) -> None:
        assert media().focal_point(Image.new("RGB", (300, 200), "white")) == (0.5, 0.5)

    def test_fr_c3_7_dominant_colours_by_share(self) -> None:
        img = Image.new("RGB", (400, 400), "#ff0000")
        img.paste(Image.new("RGB", (400, 100), "#0000ff"), (0, 300))
        assert media().dominant_colours(img) == ["#ff0000", "#0000ff"]


class TestFitImage:
    def _image(self, size: tuple[int, int], mode: str = "RGB", ext: str = "webp") -> bytes:
        buf = io.BytesIO()
        colour = (200, 30, 30, 0) if mode == "RGBA" else (200, 30, 30)
        Image.new(mode, size, colour).save(buf, media().PIL_FORMATS[ext])
        return buf.getvalue()

    def test_fr_h5_a_webp_becomes_a_jpeg_of_the_same_size(self) -> None:
        out = media().fit_image(self._image((40, 50)), "webp", ratio=(0.8, 1.91), max_bytes=None)
        assert (out.ext, out.width, out.height) == ("jpg", 40, 50)
        assert media().sniff(out.data) == ("image", "jpg")

    @pytest.mark.parametrize("size", [(101, 999), (999, 101), (7, 1000), (1000, 7), (333, 1001)])
    def test_fr_h5_an_odd_aspect_is_cropped_inside_the_limits(self, size: tuple[int, int]) -> None:
        out = media().fit_image(self._image(size), "webp", ratio=(0.8, 1.91), max_bytes=None)
        assert out.width is not None and out.height is not None
        assert 0.8 <= out.width / out.height <= 1.91
        assert min(out.width, out.height) == min(size)  # only the long side is cut

    def test_fr_h5_too_many_bytes_make_it_smaller(self) -> None:
        noise = Image.effect_noise((600, 600), 100).convert("RGB")
        buf = io.BytesIO()
        noise.save(buf, "PNG")
        out = media().fit_image(buf.getvalue(), "png", ratio=None, max_bytes=60_000)
        assert len(out.data) <= 60_000
        assert out.width == out.height
        assert out.width is not None and 100 < out.width < 600

    def test_fr_h5_transparent_parts_become_white(self) -> None:
        out = media().fit_image(
            self._image((20, 20), "RGBA", "png"), "png", ratio=None, max_bytes=None
        )
        with Image.open(io.BytesIO(out.data)) as im:
            assert im.getpixel((10, 10)) == (255, 255, 255)
