"""OpenAIModerationProvider: the Moderations API (omni-moderation-latest, free)."""

import base64

import openai
from openai.types import ModerationMultiModalInputParam

from app.core.errors import AppError
from app.providers.image.openai import _sdk_error
from app.providers.moderation.base import ModerationProvider, ModerationResult
from app.providers.text.base import ProviderError
from app.services.asset_media import sniff

MODEL = "omni-moderation-latest"
MIME = {"jpg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp"}


class OpenAIModerationProvider(ModerationProvider):
    def __init__(self, client: openai.AsyncOpenAI) -> None:
        self.client = client

    async def moderate(
        self, *, text: str | None = None, image: bytes | None = None
    ) -> ModerationResult:
        part: ModerationMultiModalInputParam
        if image is None:
            part = {"type": "text", "text": text or ""}
        else:
            url = f"data:{_mime(image)};base64,{base64.b64encode(image).decode()}"
            part = {"type": "image_url", "image_url": {"url": url}}
        try:
            response = await self.client.moderations.create(model=MODEL, input=[part])
        except (openai.APIConnectionError, openai.APIStatusError) as exc:
            error = _sdk_error(exc)
        else:
            if len(response.results) != 1:
                raise ProviderError("invalid_output", retryable=False)
            result = response.results[0]
            names = [n for n, hit in result.categories.model_dump(by_alias=True).items() if hit]
            return ModerationResult(result.flagged, names)
        # Raised outside the except block: the SDK error (body, request, key) is not even chained.
        raise error


def _mime(image: bytes) -> str:
    try:
        ext = sniff(image)[1]
    except AppError:
        ext = ""
    if ext not in MIME:  # a video, a font or unknown bytes
        raise ProviderError("unsupported_image", retryable=False)
    return MIME[ext]
