"""The EmailProvider interface (FR-N1): one plain-text email at a time."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    text: str


class EmailError(Exception):
    """The email could not be sent. The message never holds the address or body."""


class EmailProvider(ABC):
    @abstractmethod
    async def send(self, email: Email) -> None:
        """Raises EmailError when the email could not be handed over."""
