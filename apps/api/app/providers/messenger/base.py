"""The Messenger interface (FR-N1, FR-G7): one chat message at a time, made from a template that
the operator had approved, because a business can't open a chat with words of its own."""

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

# What each template is for; docs/RUNBOOK.md has their texts.
Template = Literal["photo_request", "approval", "approval_text", "code"]
PHONE = re.compile(r"\+[1-9][0-9]{7,14}")


@dataclass(frozen=True)
class Message:
    to: str  # E.164, "+33612345678"
    template: Template
    params: tuple[str, ...]  # the template's {{1}}, {{2}}, ...
    links: tuple[str, ...] = ()  # one per button: what follows the address in the template
    image_url: str | None = None  # the header of the templates that have one


class MessengerError(Exception):
    """The message could not be sent. It never holds the number or the text."""


class Messenger(ABC):
    @abstractmethod
    async def send(self, message: Message) -> None:
        """Raises MessengerError when the message could not be handed over."""


def normalize_phone(value: str) -> str:
    """The number as E.164: spaces, punctuation and a "(0)" (dialled only inside the country) go,
    00 becomes +. ValueError without a country code."""
    digits = re.sub(r"\(0\)|[\s().\-/]", "", value)
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if not PHONE.fullmatch(digits):
        raise ValueError("must be a phone number with its country code, like +33 6 12 34 56 78")
    return digits
