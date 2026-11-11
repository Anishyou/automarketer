"""FakeModerationProvider: one fixed result (or error) for every call. No network."""

from typing import Any

from app.providers.moderation.base import ModerationProvider, ModerationResult
from app.providers.text.base import ProviderError


class FakeModerationProvider(ModerationProvider):
    def __init__(self, result: ModerationResult | ProviderError | None = None) -> None:
        self.result = result or ModerationResult(False, [])
        self.calls: list[dict[str, Any]] = []

    async def moderate(
        self, *, text: str | None = None, image: bytes | None = None
    ) -> ModerationResult:
        self.calls.append({"text": text, "image": image})
        if isinstance(self.result, ProviderError):
            raise self.result
        return self.result
