"""FakeMessenger: keeps every message in memory (PROVIDERS=fake)."""

from app.providers.messenger.base import Message, Messenger


class FakeMessenger(Messenger):
    def __init__(self) -> None:
        self.sent: list[Message] = []

    async def send(self, message: Message) -> None:
        self.sent.append(message)
