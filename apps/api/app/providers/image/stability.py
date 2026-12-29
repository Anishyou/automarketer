"""StabilityImageProvider: Stability AI's Stable Image API, base64 PNG output. It draws new images
only: it has no way to change a photo by an instruction alone."""

import asyncio
import base64
import binascii
import secrets

from pydantic import BaseModel, SecretStr, ValidationError

from app.core.safe_http import FetchError, SafeHttpClient
from app.providers.image.base import GeneratedImage, ImageProvider, ImageResult
from app.providers.text.base import ProviderError

GENERATE = "https://api.stability.ai/v2beta/stable-image/generate/"
SERVICES = {"stable-image-core": "core", "stable-image-ultra": "ultra"}
TIMEOUT = 120.0
MAX_BYTES = 30 * 1024 * 1024


class _Image(BaseModel):
    image: str
    finish_reason: str
    seed: int | None = None


class StabilityImageProvider(ImageProvider):
    edits = False

    def __init__(self, api_key: SecretStr, http: SafeHttpClient | None = None) -> None:
        self._key = api_key
        self._http = http

    async def generate(
        self, *, model: str, prompt: str, aspect: str, n: int, seed: int | None
    ) -> ImageResult:
        if self._http is not None:
            return await self._generate(self._http, model, prompt, aspect, n, seed)
        # No wait between the images of one batch: this client only ever calls this API.
        async with SafeHttpClient(
            timeout=TIMEOUT, max_bytes=MAX_BYTES, min_host_interval=0
        ) as http:
            return await self._generate(http, model, prompt, aspect, n, seed)

    async def edit(
        self, *, model: str, prompt: str, image: bytes, mask: bytes | None, size: tuple[int, int]
    ) -> ImageResult:
        raise ProviderError("unsupported", retryable=False)  # the registry never asks: `edits`

    async def _generate(
        self, http: SafeHttpClient, model: str, prompt: str, aspect: str, n: int, seed: int | None
    ) -> ImageResult:
        found = await asyncio.gather(
            *(
                self._one(http, model, prompt, aspect, None if seed is None else seed + i)
                for i in range(n)  # the API draws one image a call
            ),
            return_exceptions=True,
        )
        images = [r for r in found if isinstance(r, GeneratedImage)]
        for result in found:
            if isinstance(result, ProviderError):
                # The images that were drawn are billed, though the batch is not used.
                raise ProviderError(
                    result.code, retryable=result.retryable, output_tokens=len(images)
                ) from None
            if isinstance(result, BaseException):
                raise result
        return ImageResult(images, 0, n)  # priced per image: one output token each

    async def _one(
        self, http: SafeHttpClient, model: str, prompt: str, aspect: str, seed: int | None
    ) -> GeneratedImage:
        fields = {"prompt": prompt, "aspect_ratio": aspect, "output_format": "png"}
        if seed is not None:
            fields["seed"] = str(seed)
        boundary = secrets.token_hex(16)
        body = "".join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
            for name, value in fields.items()
        )
        try:
            response = await http.post(
                GENERATE + SERVICES[model],
                json=f"{body}--{boundary}--\r\n".encode(),
                headers={
                    "Authorization": f"Bearer {self._key.get_secret_value()}",
                    "Accept": "application/json",
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                },
                max_bytes=MAX_BYTES,
            )
        except FetchError as exc:
            raise ProviderError(
                exc.code, retryable=exc.code in ("dns_error", "connection", "timeout")
            ) from None
        status = response.status
        if status != 200:
            raise ProviderError(f"http_{status}", retryable=status == 429 or status >= 500)
        try:
            result = _Image.model_validate_json(response.content)
            data = base64.b64decode(result.image, validate=True)
        except (ValidationError, binascii.Error):
            raise ProviderError("invalid_output", retryable=False) from None
        if result.finish_reason != "SUCCESS":  # CONTENT_FILTERED: a blurred image
            raise ProviderError("content_filtered", retryable=False)
        return GeneratedImage(data, result.seed)
