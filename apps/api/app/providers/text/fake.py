"""FakeTextProvider: scripted outputs, then CANNED per schema. No network."""

from collections import deque
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel

from app.providers.text.base import ProviderError, TextCompletion, TextProvider

# Output class name -> JSON text returned once the script is empty. Later jobs add entries.
CANNED: dict[str, str] = {}


class FakeTextProvider(TextProvider):
    def __init__(self, script: Iterable[str | ProviderError] = ()) -> None:
        self.script: deque[str | ProviderError] = deque(script)
        self.calls: list[dict[str, Any]] = []

    async def complete_json(
        self, *, model: str, system: str, prompt: str, output: type[BaseModel]
    ) -> TextCompletion:
        name = output.__name__
        self.calls.append({"model": model, "system": system, "prompt": prompt, "output": name})
        if self.script:
            item = self.script.popleft()
            if isinstance(item, ProviderError):
                raise item
            text = item
        elif name in CANNED:
            text = CANNED[name]
        else:
            raise LookupError(f"FakeTextProvider has no canned output for {name}")
        return TextCompletion(text, (len(system) + len(prompt)) // 4, len(text) // 4)
