"""Pillow text layout shared by the video text layers (FR-F2) and image overlays (FR-E4)."""

import io
import math

from PIL import Image, ImageColor, ImageDraw, ImageFont

SHRINK_STEPS = 30  # 0.9**30 is about 4 % of the starting text size

Font = ImageFont.FreeTypeFont | ImageFont.ImageFont


def load_font(font: bytes | None, px: int) -> Font:
    """The brand TTF/OTF at px, else Pillow's bundled face (no font file needed)."""
    if font is None:
        return ImageFont.load_default(size=px)
    return ImageFont.truetype(io.BytesIO(font), px)


def wrap(draw: ImageDraw.ImageDraw, text: str, font: Font, width: int) -> str:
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


def ink(colour: str) -> str:
    """Black or white, whichever has the higher WCAG contrast on colour (the web's inkOn)."""
    channels = [c / 255 for c in ImageColor.getrgb(colour)[:3]]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05
    return "white" if 1.05 / lum >= lum / 0.05 else "black"


def text_image(
    text: str,
    font: Font,
    width: int,
    height: int,
    fill: str | tuple[int, ...] = "white",
    stroke: int = 0,
) -> Image.Image | None:
    """The wrapped text on a tight transparent image, or None when it exceeds width x height; a
    `stroke` in the same colour makes it bolder."""
    draw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    wrapped = wrap(draw, text, font, width - 2 * stroke)
    left, top, right, bottom = draw.multiline_textbbox(
        (0, 0), wrapped, font=font, align="center", stroke_width=stroke
    )
    box = (max(1, math.ceil(right - left)), max(1, math.ceil(bottom - top)))
    if box[0] > width or box[1] > height:  # checked before allocating: font metrics are untrusted
        return None
    im = Image.new("RGBA", box, (0, 0, 0, 0))
    ImageDraw.Draw(im).multiline_text(
        (-left, -top), wrapped, font=font, fill=fill, align="center", stroke_width=stroke
    )
    return im
