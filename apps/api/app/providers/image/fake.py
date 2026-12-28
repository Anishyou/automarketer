"""FakeImageProvider: small solid PNGs coloured by their seed, and photos tinted by their edit
prompt. No network."""

import hashlib
import io
from collections import deque
from collections.abc import Iterable
from typing import Any

from PIL import Image

from app.providers.image.base import GeneratedImage, ImageProvider, ImageResult
from app.providers.text.base import ProviderError

SIZES = {"1:1": (256, 256), "4:5": (256, 320), "9:16": (288, 512), "16:9": (512, 288)}


class FakeImageProvider(ImageProvider):
    def __init__(self, script: Iterable[ProviderError] = ()) -> None:
        self.script: deque[ProviderError] = deque(script)
        self.calls: list[dict[str, Any]] = []

    async def generate(
        self, *, model: str, prompt: str, aspect: str, n: int, seed: int | None
    ) -> ImageResult:
        self.calls.append(
            {"model": model, "prompt": prompt, "aspect": aspect, "n": n, "seed": seed}
        )
        if self.script:
            raise self.script.popleft()
        images = []
        for i in range(n):
            if seed is None:
                digest = hashlib.sha256(f"{prompt}\0{i}".encode()).digest()
                image_seed = int.from_bytes(digest[:4]) % 2**31
            else:
                image_seed = seed + i
            images.append(GeneratedImage(_png(SIZES[aspect], image_seed), image_seed))
        return ImageResult(images, len(prompt) // 4, 0)

    async def edit(
        self, *, model: str, prompt: str, image: bytes, mask: bytes | None, size: tuple[int, int]
    ) -> ImageResult:
        self.calls.append(
            {"model": model, "prompt": prompt, "image": image, "mask": mask, "size": size}
        )
        if self.script:
            raise self.script.popleft()
        r, g, b = hashlib.sha256(prompt.encode()).digest()[:3]
        with Image.open(io.BytesIO(image)) as photo:
            tinted = Image.blend(photo.convert("RGB"), Image.new("RGB", photo.size, (r, g, b)), 0.3)
        buf = io.BytesIO()
        tinted.save(buf, "PNG")
        return ImageResult([GeneratedImage(buf.getvalue(), None)], len(prompt) // 4, 0)


def _png(size: tuple[int, int], seed: int) -> bytes:
    # An odd multiplier is a bijection mod 2**24, so seeds that differ there differ in colour.
    rgb = (seed * 2654435761) & 0xFFFFFF
    buf = io.BytesIO()
    Image.new("RGB", size, (rgb >> 16, (rgb >> 8) & 0xFF, rgb & 0xFF)).save(buf, "PNG")
    return buf.getvalue()
