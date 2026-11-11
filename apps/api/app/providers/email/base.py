"""The EmailProvider interface (FR-N1): one email at a time, plain text with an optional HTML
alternative (FR-G6)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    text: str
    html: str | None = None


class EmailError(Exception):
    """The email could not be sent. The message never holds the address or body."""


class EmailProvider(ABC):
    @abstractmethod
    async def send(self, email: Email) -> None:
        """Raises EmailError when the email could not be handed over."""
