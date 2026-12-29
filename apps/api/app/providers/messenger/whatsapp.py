"""WhatsAppMessenger: Meta's WhatsApp Cloud API (PROVIDERS=real). A 200 means that Meta took the
message, not that it arrived."""

from typing import Any

from pydantic import SecretStr

from app.core.safe_http import FetchError, SafeHttpClient
from app.providers.messenger.base import Message, Messenger, MessengerError

API = "https://graph.facebook.com"
TIMEOUT = 20.0
MAX_BYTES = 64 * 1024
LANGUAGE = "en"
PREFIX = "automarketer_"  # the templates' names in the operator's WhatsApp account


class WhatsAppMessenger(Messenger):
    def __init__(
        self,
        phone_number_id: str,
        token: SecretStr,
        version: str,
        http: SafeHttpClient | None = None,
    ) -> None:
        self._url = f"{API}/{version}/{phone_number_id}/messages"
        self._token = token
        self._http = http

    async def send(self, message: Message) -> None:
        if self._http is not None:
            return await self._send(self._http, message)
        async with SafeHttpClient(
            timeout=TIMEOUT, max_bytes=MAX_BYTES, min_host_interval=0
        ) as http:
            await self._send(http, message)

    async def _send(self, http: SafeHttpClient, message: Message) -> None:
        try:
            response = await http.post(
                self._url,
                json=body(message),
                headers={"Authorization": f"Bearer {self._token.get_secret_value()}"},
                max_bytes=MAX_BYTES,
            )
        except FetchError as exc:
            raise MessengerError(f"WhatsApp send failed: {exc.code}") from None
        if response.status != 200:  # the answer's body can repeat the number
            raise MessengerError(f"WhatsApp send failed: http_{response.status}")


def body(message: Message) -> dict[str, Any]:
    components: list[dict[str, Any]] = []
    if message.image_url is not None:
        image = {"type": "image", "image": {"link": message.image_url}}
        components.append({"type": "header", "parameters": [image]})
    # A parameter may not hold a line break or a run of spaces.
    texts = [{"type": "text", "text": " ".join(p.split())} for p in message.params]
    components.append({"type": "body", "parameters": texts})
    for i, link in enumerate(message.links):
        components.append(
            {
                "type": "button",
                "sub_type": "url",
                "index": str(i),
                "parameters": [{"type": "text", "text": link}],
            }
        )
    return {
        "messaging_product": "whatsapp",
        "to": message.to,
        "type": "template",
        "template": {
            "name": PREFIX + message.template,
            "language": {"code": LANGUAGE},
            "components": components,
        },
    }
