"""FakeTextProvider: scripted outputs, then CANNED per schema. No network."""

import json
from collections import deque
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel

from app.providers.text.base import ProviderError, TextCompletion, TextProvider


def _field(value: Any, confidence: float, snippet: str | None = None) -> dict[str, Any]:
    evidence = {"url": "https://example.com/", "snippet": snippet} if snippet else None
    return {"value": value, "confidence": confidence, "evidence": evidence}


# A BrandProfile (FR-B4); evidence URLs outside the crawl are cleared on save.
_BRAND_PROFILE = {
    "name": _field("Nori Kitchen", 0.95, "Nori Kitchen"),
    "tagline": _field("Hand rolls, made to order", 0.8, "Hand rolls, made to order"),
    "description": _field(
        "A small Japanese kitchen serving hand rolls and seasonal small plates.", 0.7
    ),
    "industry": _field({"vertical": "restaurant", "speciality": "Japanese hand rolls"}, 0.9),
    "products": _field(
        [
            {"name": "Hand roll set", "description": "Five hand rolls, chef's choice"},
            {"name": "Miso soup", "description": "White miso with tofu and wakame"},
        ],
        0.7,
    ),
    "usps": _field(["Rolled to order at the counter", "Fish delivered daily"], 0.6),
    "audiences": _field(
        [
            {"who": "Office workers nearby", "wants": "A quick, fresh lunch"},
            {"who": "Couples on a date night", "wants": "A counter seat and a show"},
        ],
        0.6,
    ),
    "tone": _field(
        {
            "words": ["warm", "precise", "playful"],
            "dos": ["Name the fish", "Keep it short"],
            "donts": ["Use slang", "Promise discounts"],
        },
        0.5,
    ),
    "colours": _field(["#1A73E8", "#FF0000"], 0.6),
    "fonts": _field([], 0.2),
    "locations": _field(["12 Market Street, Springfield"], 0.8),
    "languages": _field(["en"], 0.9),
    "offers": _field([{"what": "Happy hour hand rolls", "when": "Weekdays 3-5pm"}], 0.5),
    "hashtags": _field(["#norikitchen", "#handrolls"], 0.4),
    "competitors": _field([], 0.1),
}

# Content pillars (FR-D2): Nori Kitchen's, as in apps/web/mocks/strategies.ts.
_CONTENT_PILLARS = {
    "pillars": [
        {
            "name": "Menu hero",
            "angles": ["One dish, close up, with what's in it", "The broth, 18 hours in"],
        },
        {
            "name": "Behind the scenes",
            "angles": ["Prep before the doors open", "Who makes the noodles", "Tasting a new sake"],
        },
        {"name": "Offers", "angles": ["The weekday lunch set", "A seasonal special"]},
        {"name": "Events", "angles": ["Halloween ramen night", "A sake tasting evening"]},
        {
            "name": "Social proof",
            "angles": ["A regular's favourite order", "A review in their words"],
        },
    ]
}

# Output class name -> JSON text returned once the script is empty. Later jobs add entries.
CANNED: dict[str, str] = {
    "BrandProfile": json.dumps(_BRAND_PROFILE),
    "ClaimCheck": '{"claims": []}',  # the brand-safety gate (FR-E5): no unsupported claim
    "ContentPillars": json.dumps(_CONTENT_PILLARS),
}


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
