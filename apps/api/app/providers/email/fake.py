"""FakeEmailProvider: keeps every email in memory (PROVIDERS=fake)."""

from app.providers.email.base import Email, EmailProvider


class FakeEmailProvider(EmailProvider):
    def __init__(self) -> None:
        self.sent: list[Email] = []

    async def send(self, email: Email) -> None:
        self.sent.append(email)
