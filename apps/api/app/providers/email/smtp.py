"""SmtpEmailProvider: SMTP with STARTTLS through aiosmtplib (PROVIDERS=real)."""

from email.message import EmailMessage

import aiosmtplib

from app.providers.email.base import Email, EmailError, EmailProvider


class SmtpEmailProvider(EmailProvider):
    def __init__(
        self,
        host: str,
        port: int,
        sender: str,
        username: str | None = None,
        password: str | None = None,
    ) -> None:
        self.host, self.port, self.sender = host, port, sender
        self.username, self.password = username, password

    async def send(self, email: Email) -> None:
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = email.to
        message["Subject"] = email.subject
        message.set_content(email.text)
        if email.html is not None:
            message.add_alternative(email.html, subtype="html")
        try:
            await aiosmtplib.send(
                message,
                hostname=self.host,
                port=self.port,
                username=self.username,
                password=self.password,
                start_tls=True,
                timeout=10,
            )
        except (aiosmtplib.SMTPException, OSError, TimeoutError) as exc:
            # from None: SMTP errors can repeat the recipient address.
            raise EmailError(f"SMTP send failed: {type(exc).__name__}") from None
