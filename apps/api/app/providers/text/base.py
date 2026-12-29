"""The TextProvider interface (FR-E7). Providers return raw text; the registry validates it."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from pydantic import BaseModel


@dataclass(frozen=True)
class TextCompletion:
    text: str
    input_tokens: int
    output_tokens: int


class ProviderError(Exception):
    """A failed provider call. The message is the code only, never a body, prompt or key. The
    tokens are what the provider bills for it all the same."""

    def __init__(
        self, code: str, *, retryable: bool, input_tokens: int = 0, output_tokens: int = 0
    ) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.input_tokens, self.output_tokens = input_tokens, output_tokens


class TextProvider(ABC):
    @abstractmethod
    async def complete_json(
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        output: type[BaseModel],
        image: bytes | None = None,
    ) -> TextCompletion:
        """Asks for JSON matching `output`'s schema, about `image` (a JPEG) when there is one, and
        returns the raw, unvalidated text."""
