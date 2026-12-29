"""Chat messages (FR-N1, FR-G7). build_messenger picks the provider from Settings.PROVIDERS."""

from app.core.settings import Settings
from app.providers.messenger.base import Messenger
from app.providers.messenger.fake import FakeMessenger
from app.providers.messenger.whatsapp import WhatsAppMessenger


def build_messenger(settings: Settings) -> Messenger | None:
    """None when WhatsApp is not set up: everything then goes by email only."""
    if settings.providers == "fake":
        return FakeMessenger()
    if settings.whatsapp_phone_number_id is None or settings.whatsapp_access_token is None:
        return None
    return WhatsAppMessenger(
        settings.whatsapp_phone_number_id,
        settings.whatsapp_access_token,
        settings.whatsapp_api_version,
    )
