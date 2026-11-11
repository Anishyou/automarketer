"""The ModerationProvider interface (NFR-S10)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class ModerationResult:
    flagged: bool
    categories: list[str]  # the flagged category names, e.g. "violence"


class ModerationProvider(ABC):
    @abstractmethod
    async def moderate(
        self, *, text: str | None = None, image: bytes | None = None
    ) -> ModerationResult:
        """Moderates exactly one of `text` or `image`; raises ProviderError when it cannot."""
