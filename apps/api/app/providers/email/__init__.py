"""Email delivery (FR-N1). build_email picks the provider from Settings.PROVIDERS."""

from app.core.settings import Settings
from app.providers.email.base import EmailProvider
from app.providers.email.fake import FakeEmailProvider
from app.providers.email.smtp import SmtpEmailProvider


def build_email(settings: Settings) -> EmailProvider:
    if settings.providers == "fake":
        return FakeEmailProvider()
    # The settings validators make both required when PROVIDERS is real.
    assert settings.smtp_host is not None and settings.email_from is not None
    password = settings.smtp_password
    return SmtpEmailProvider(
        settings.smtp_host,
        settings.smtp_port,
        settings.email_from,
        settings.smtp_username,
        password.get_secret_value() if password else None,
    )
