"""OpenAIImageProvider: the Images API (gpt-image-1), base64 output, no seed."""

import base64
import binascii

import openai
from openai.types import ImagesResponse

from app.providers.image.base import GeneratedImage, ImageProvider, ImageResult
from app.providers.text.base import ProviderError

SIZES = {"1:1": "1024x1024", "4:5": "1024x1536", "9:16": "1024x1536", "16:9": "1536x1024"}


class OpenAIImageProvider(ImageProvider):
    def __init__(self, client: openai.AsyncOpenAI) -> None:
        self.client = client

    async def generate(
        self, *, model: str, prompt: str, aspect: str, n: int, seed: int | None
    ) -> ImageResult:
        try:
            response = await self.client.images.generate(
                model=model, prompt=prompt, n=n, size=SIZES[aspect], timeout=120
            )
        except (openai.APIConnectionError, openai.APIStatusError) as exc:
            error = _sdk_error(exc)
        else:
            return _decode(response, n)
        # Raised outside the except block: the SDK error (body, request, key) is not even chained.
        raise error


def _sdk_error(exc: openai.APIConnectionError | openai.APIStatusError) -> ProviderError:
    if isinstance(exc, openai.APITimeoutError):  # a subclass of APIConnectionError
        return ProviderError("timeout", retryable=True)
    if isinstance(exc, openai.APIConnectionError):
        return ProviderError("connection", retryable=True)
    status = exc.status_code
    return ProviderError(f"http_{status}", retryable=status == 429 or status >= 500)


def _decode(response: ImagesResponse, n: int) -> ImageResult:
    encoded = [item.b64_json for item in response.data or []]
    try:
        images = [GeneratedImage(base64.b64decode(e, validate=True), None) for e in encoded if e]
    except binascii.Error:
        images = []
    if len(images) != n:  # also a missing b64_json or bad base64
        raise ProviderError("invalid_output", retryable=False)
    usage = response.usage
    return ImageResult(
        images, usage.input_tokens if usage else 0, usage.output_tokens if usage else 0
    )
