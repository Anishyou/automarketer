"""FakeTextProvider: scripted outputs, then CANNED per schema. No network."""

import json
from collections import deque
from collections.abc import Callable, Iterable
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

# Calendar ideas (FR-D3): Nori Kitchen's first slots, as in apps/web/mocks/calendar.ts.
_CALENDAR_IDEAS = [
    ("Pumpkin miso ramen, only on Halloween", "Halloween ramen night on Saturday"),
    ("The weekday lunch set, back for winter", "First cold week"),
    ("Carving lanterns with the kitchen team", "Halloween ramen night on Saturday"),
    ("Tonight's Halloween menu, dish by dish", "Halloween ramen night tonight"),
    ("Tonkotsu, 18 hours in the pot", "First cold week"),
    ("Warm up at lunch for under 15 pounds", "First cold week"),
    ("A regular's bonfire night order", "Bonfire night on 5 Nov"),
    ("Rolling noodles before the doors open", "Saturday lunch rush"),
    ("Five gyoza, five fillings", "New winter fillings this week"),
    ("Lunch set with a free green tea refill", "Mid-week lunch slump"),
    ("Sake tasting evening, 20 seats", "Tasting on 19 Nov"),
    ("A review in our guest's words", "Weekend bookings open"),
    ("Choosing the winter sake list", "Tasting on 19 Nov"),
    ("Gift cards for the festive season", "Christmas parties start booking"),
    ("Tonight: the sake tasting", "Tasting tonight"),
    ("Winter miso ramen arrives", "First frost forecast"),
]


def _calendar_ideas(output: type[BaseModel]) -> str:
    n = output.model_json_schema()["properties"]["ideas"]["maxItems"]  # as many as the slots
    pairs = [_CALENDAR_IDEAS[i % len(_CALENDAR_IDEAS)] for i in range(n)]
    return json.dumps(
        {"ideas": [{"idea": i, "why_now": w, "offer": None, "weather": False} for i, w in pairs]}
    )


# Post copy (FR-E1): one Nori Kitchen post, about its real food (shows_real).
_POST_COPY = {
    "hook": "Eighteen hours in the pot.",
    "body": "Our tonkotsu broth simmers from first light until the doors open.\nRich, silky and "
    "served with fresh noodles every lunch.",
    "cta": "Book a counter seat for lunch this week.",
    "alt_text": "A bowl of tonkotsu ramen with sliced pork and a soft egg on a wooden counter",
    "image_subject": "A steaming bowl of tonkotsu ramen on a wooden counter, warm light",
    "shows_real": True,
    "hook_on_image": True,  # plain ASCII, so overlay.can_render draws it (FR-E4)
}
_POST_TAGS = ["ramen", "tonkotsu", "japanesefood", "lunchtime", "eatlocal"]
_FIRST_COMMENT = "Ask for extra chilli oil at the counter."


def _post_copy(output: type[BaseModel]) -> str:
    props = output.model_json_schema()["properties"]
    n = props["hashtags"].get("minItems", 0)  # as few hashtags as the platform allows
    extra = {"first_comment": _FIRST_COMMENT} if "first_comment" in props else {}
    return json.dumps({**_POST_COPY, "hashtags": _POST_TAGS[:n], **extra})


def _video_script(output: type[BaseModel]) -> str:
    n = output.model_json_schema()["properties"]["scenes"]["maxItems"]
    lines = [_VIDEO_LINES[i % len(_VIDEO_LINES)] for i in range(n)]
    return json.dumps({"scenes": [{"caption": c, "voice_over": v} for c, v in lines]})


_VIDEO_LINES = [
    ("This pot never sleeps.", "Our broth has been on since yesterday."),
    ("Eighteen hours of patience.", "Bones, water and time, nothing else."),
    ("Noodles cut this morning.", "We make them fresh for every lunch."),
    ("Eight seats at the counter.", "Sit close and watch it happen."),
    ("Save yours for lunch.", "Book a counter seat this week."),
]
_POST_HOOKS = ("First bowl at noon.", "Broth has a bedtime.", "Ask what's in the pot.")


def _post_alternatives(output: type[BaseModel]) -> str:
    option = next(
        d for d in output.model_json_schema()["$defs"].values() if "hook" in d["properties"]
    )
    n = option["properties"]["hashtags"].get("minItems", 0)
    extra = {"first_comment": _FIRST_COMMENT} if "first_comment" in option["properties"] else {}
    copy = {k: _POST_COPY[k] for k in ("body", "cta")}
    return json.dumps(
        {
            "options": [
                {"hook": hook, **copy, "hashtags": _POST_TAGS[:n], **extra} for hook in _POST_HOOKS
            ]
        }
    )


# The voice of FakeAggregator's Instagram posts (FR-N3).
_VOICE_ANALYSIS = {
    "words": ["warm", "plain-spoken", "proud"],
    "dos": ["Open with what's cooking", "Name the people behind it"],
    "donts": ["Shout about discounts"],
    "tone_post": 1,
    "themes": [
        {"name": "The team at work", "posts": [2, 5]},
        {"name": "On the menu", "posts": [1, 4]},
        {"name": "The room", "posts": [3]},
    ],
}

_VOICE_SAMPLES = {
    "idea": "The first bowl of the day",
    "captions": [
        {
            "tone": "Warm",
            "caption": "The broth has been on since dawn, and the first bowl is always our "
            "favourite. Come in and share it with us.",
        },
        {
            "tone": "Playful",
            "caption": "Our broth got up at 5am so you didn't have to. The least you can do is "
            "show up hungry. 🍜",
        },
        {
            "tone": "Matter-of-fact",
            "caption": "Broth simmered since 5am. Noodles made today. Doors open at noon.",
        },
    ],
}

# Output class name -> JSON text (or a function of the output class giving it) returned once the
# script is empty. Later jobs add entries.
_WEEKLY_LEARNINGS = {
    "learnings": [
        {
            "text": "Show the food close up and open with the dish.",
            "evidence": "The post with the most engagements opened with the dish.",
            "posts": [1],
            "metric": "engagements",
        },
        {
            "text": "Post hand rolls before lunch.",
            "evidence": "Based on only a few posts so far.",
            "posts": [],
            "metric": None,
        },
    ]
}

CANNED: dict[str, str | Callable[[type[BaseModel]], str]] = {
    "BrandProfile": json.dumps(_BRAND_PROFILE),
    "CalendarIdeas": _calendar_ideas,
    "ClaimCheck": '{"claims": []}',  # the brand-safety gate (FR-E5): no unsupported claim
    "ContentPillars": json.dumps(_CONTENT_PILLARS),
    "PostAlternatives": _post_alternatives,
    "PostCopy": _post_copy,
    "VideoScript": _video_script,
    "WeeklyLearnings": json.dumps(_WEEKLY_LEARNINGS),
    "VoiceSamples": json.dumps(_VOICE_SAMPLES),
    "AltText": json.dumps({"alt_text": "A bowl of ramen on a wooden counter"}),
    "VoiceAnalysis": json.dumps(_VOICE_ANALYSIS),
}


class FakeTextProvider(TextProvider):
    def __init__(self, script: Iterable[str | ProviderError] = ()) -> None:
        self.script: deque[str | ProviderError] = deque(script)
        self.calls: list[dict[str, Any]] = []

    async def complete_json(
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        output: type[BaseModel],
        image: bytes | None = None,
    ) -> TextCompletion:
        name = output.__name__
        call = {"model": model, "system": system, "prompt": prompt, "output": name}
        self.calls.append(call if image is None else {**call, "image": image})
        if self.script:
            item = self.script.popleft()
            if isinstance(item, ProviderError):
                raise item
            text = item
        elif name in CANNED:
            canned = CANNED[name]
            text = canned if isinstance(canned, str) else canned(output)
        else:
            raise LookupError(f"FakeTextProvider has no canned output for {name}")
        return TextCompletion(text, (len(system) + len(prompt)) // 4, len(text) // 4)
