"""The WhatsApp messenger (FR-N1, FR-G7): what it sends, what its errors say, and phone numbers."""

import json
from collections.abc import Callable

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.core.safe_http import SafeHttpClient
from app.core.settings import Settings
from app.providers.messenger import build_messenger
from app.providers.messenger.base import Message, MessengerError, normalize_phone
from app.providers.messenger.fake import FakeMessenger
from app.providers.messenger.whatsapp import WhatsAppMessenger
from tests.helpers import real_settings

TOKEN = "test-token-123"  # noqa: S105
SECRET = "SECRET-RESPONSE-BODY-TEXT"  # noqa: S105


async def resolver(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]


def whatsapp(handler: Callable[[httpx.Request], httpx.Response]) -> WhatsAppMessenger:
    http = SafeHttpClient(
        resolver=resolver, transport=httpx.MockTransport(handler), min_host_interval=0
    )
    return WhatsAppMessenger("1234", SecretStr(TOKEN), "v24.0", http)


APPROVAL = Message(
    to="+33612345678",
    template="approval",
    params=("Nori", "Fri 2 Jan, 12:00", "Instagram", "Soup.\n\nCome   by"),
    links=("one.a.x", "one.s.x"),
    image_url="https://media.example/a.jpg?sig=1",
)


async def test_fr_g7_whatsapp_sends_the_template_with_its_photo_and_buttons() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"messages": [{"id": "wamid.1"}]})

    await whatsapp(handler).send(APPROVAL)

    (request,) = seen
    assert (request.method, request.url.path) == ("POST", "/v24.0/1234/messages")
    assert request.headers["host"] == "graph.facebook.com"
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    sent = json.loads(request.content)
    assert (sent["messaging_product"], sent["to"], sent["type"]) == (
        "whatsapp",
        "+33612345678",
        "template",
    )
    assert (sent["template"]["name"], sent["template"]["language"]) == (
        "automarketer_approval",
        {"code": "en"},
    )
    header, body, approve, skip = sent["template"]["components"]
    assert header == {
        "type": "header",
        "parameters": [{"type": "image", "image": {"link": APPROVAL.image_url}}],
    }
    # A parameter may hold no line break and no run of spaces.
    assert [p["text"] for p in body["parameters"]] == [*APPROVAL.params[:3], "Soup. Come by"]
    assert [(b["sub_type"], b["index"], b["parameters"]) for b in (approve, skip)] == [
        ("url", "0", [{"type": "text", "text": "one.a.x"}]),
        ("url", "1", [{"type": "text", "text": "one.s.x"}]),
    ]


@pytest.mark.parametrize("status", [302, 400, 401, 429, 500])
async def test_fr_g7_a_refused_message_says_only_the_status(status: int) -> None:
    answer = httpx.Response(status, text=f"{SECRET} +33612345678")
    with pytest.raises(MessengerError) as exc:
        await whatsapp(lambda _: answer).send(APPROVAL)
    assert str(exc.value) == f"WhatsApp send failed: http_{status}"
    assert exc.value.__cause__ is None


async def test_fr_g7_a_lost_connection_is_a_messenger_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(SECRET, request=request)

    with pytest.raises(MessengerError) as exc:
        await whatsapp(handler).send(APPROVAL)
    assert SECRET not in str(exc.value)


@pytest.mark.parametrize(
    "raw",
    [
        "+33 6 12 34 56 78",
        "0033612345678",
        "+33(6)12-34-56-78",
        "+33.6.12.34.56.78",
        "+33 (0)6 12 34 56 78",
    ],
)
def test_fr_n1_a_number_is_stored_one_way(raw: str) -> None:
    assert normalize_phone(raw) == "+33612345678"


@pytest.mark.parametrize(
    "raw", ["", "0612345678", "+0612345678", "+33", "+336123456789012345", "x"]
)
def test_fr_n1_a_number_without_its_country_is_refused(raw: str) -> None:
    with pytest.raises(ValueError, match="country code"):
        normalize_phone(raw)


def test_fr_n1_whatsapp_is_off_until_both_settings_are_there() -> None:
    assert isinstance(build_messenger(Settings(_env_file=None)), FakeMessenger)
    assert build_messenger(real_settings()) is None
    assert (
        build_messenger(real_settings(whatsapp_phone_number_id="", whatsapp_access_token=""))
        is None
    )
    ready = real_settings(whatsapp_phone_number_id="1234", whatsapp_access_token=TOKEN)
    assert isinstance(build_messenger(ready), WhatsAppMessenger)


@pytest.mark.parametrize(
    "bad",
    [
        {"whatsapp_phone_number_id": "1234"},
        {"whatsapp_access_token": TOKEN},
        {"whatsapp_phone_number_id": "../x", "whatsapp_access_token": TOKEN},
        {"whatsapp_phone_number_id": "1234", "whatsapp_access_token": "a\nb"},
        {"whatsapp_api_version": "v24.0/x"},
    ],
)
def test_nfr_r7_half_or_odd_whatsapp_settings_stop_the_start(bad: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        real_settings(**bad)
