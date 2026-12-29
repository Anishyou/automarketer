"""The second providers: Anthropic text and Stability image (FR-E7, NFR-R4)."""

import base64
import json
from collections.abc import Callable
from email import message_from_bytes
from typing import Any, Literal

import anthropic
import httpx
import httpx2
import pytest
from pydantic import BaseModel, Field, SecretStr

from app.core.safe_http import SafeHttpClient
from app.providers.image.stability import StabilityImageProvider
from app.providers.text.anthropic import AnthropicTextProvider
from app.providers.text.base import ProviderError

KEY = "sk-test-123"
SECRET = "SECRET-RESPONSE-BODY-TEXT"  # noqa: S105


class Dish(BaseModel):
    name: str = Field(max_length=20)
    spice: int | None
    course: Literal["starter", "main"]


def message(content: list[dict[str, Any]], stop: str = "end_turn") -> dict[str, Any]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-sonnet-5-6",
        "content": content,
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": 11, "output_tokens": 7},
    }


def text_provider(handler: Callable[[httpx2.Request], httpx2.Response]) -> AnthropicTextProvider:
    client = anthropic.AsyncAnthropic(
        api_key=KEY,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        max_retries=0,
    )
    return AnthropicTextProvider(client)


async def ask(provider: AnthropicTextProvider, image: bytes | None = None) -> Any:
    return await provider.complete_json(
        model="claude-sonnet-5-6", system="SYS", prompt="PROMPT", output=Dish, image=image
    )


async def test_fr_e7_anthropic_sends_one_message_with_the_schema() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        thinking = {"type": "thinking", "thinking": "", "signature": "x"}
        return httpx2.Response(200, json=message([thinking, {"type": "text", "text": "{}"}]))

    result = await ask(text_provider(handler), b"JPEG")

    assert (result.text, result.input_tokens, result.output_tokens) == ("{}", 11, 7)
    (request,) = seen
    assert request.url.path == "/v1/messages"
    body = json.loads(request.content)
    assert (body["model"], body["system"]) == ("claude-sonnet-5-6", "SYS")
    source = {"type": "base64", "media_type": "image/jpeg", "data": "SlBFRw=="}
    assert body["messages"] == [
        {
            "role": "user",
            "content": [{"type": "image", "source": source}, {"type": "text", "text": "PROMPT"}],
        }
    ]
    assert body["output_config"]["effort"] == "low"
    sent = body["output_config"]["format"]
    assert sent["type"] == "json_schema"
    assert sent["schema"]["additionalProperties"] is False
    assert sent["schema"]["required"] == ["name", "spice", "course"]
    assert "maxLength" not in sent["schema"]["properties"]["name"]  # the API refuses it


@pytest.mark.parametrize("stop", ["max_tokens", "schema_enforcement_failed"])
async def test_fr_e7_an_answer_cut_short_is_no_text_but_its_tokens_count(stop: str) -> None:
    body = message([{"type": "text", "text": '{"name": "No'}], stop)
    result = await ask(text_provider(lambda _: httpx2.Response(200, json=body)))
    assert (result.text, result.input_tokens, result.output_tokens) == ("", 11, 7)


async def test_nfr_r4_a_refusal_can_go_to_the_fallback() -> None:
    body = message([], "refusal")
    with pytest.raises(ProviderError) as exc:
        await ask(text_provider(lambda _: httpx2.Response(200, json=body)))
    assert (exc.value.code, exc.value.retryable) == ("refused", True)
    assert (exc.value.input_tokens, exc.value.output_tokens) == (11, 7)  # billed all the same


@pytest.mark.parametrize(
    ("status", "retryable"), [(400, False), (401, False), (429, True), (500, True), (529, True)]
)
async def test_nfr_r4_anthropic_errors_carry_only_their_code(status: int, retryable: bool) -> None:
    body = {"type": "error", "error": {"type": "api_error", "message": SECRET}}
    with pytest.raises(ProviderError) as exc:
        await ask(text_provider(lambda _: httpx2.Response(status, json=body)))
    assert (str(exc.value), exc.value.retryable) == (f"http_{status}", retryable)
    assert exc.value.__cause__ is None


async def resolver(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]


def image_provider(handler: Callable[[httpx.Request], httpx.Response]) -> StabilityImageProvider:
    http = SafeHttpClient(
        resolver=resolver, transport=httpx.MockTransport(handler), min_host_interval=0
    )
    return StabilityImageProvider(SecretStr(KEY), http)


def drawn(data: bytes = b"PNG", reason: str = "SUCCESS", seed: int = 5) -> dict[str, Any]:
    return {"image": base64.b64encode(data).decode(), "finish_reason": reason, "seed": seed}


async def draw(provider: StabilityImageProvider, n: int = 1, seed: int | None = 5) -> Any:
    return await provider.generate(
        model="stable-image-core", prompt="Soup\r\n--x", aspect="4:5", n=n, seed=seed
    )


def form(request: httpx.Request) -> dict[str, str]:
    head = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
    parts = message_from_bytes(head + request.content).get_payload()
    assert isinstance(parts, list)
    return {
        str(p.get_param("name", header="content-disposition")): str(p.get_payload())  # type: ignore[union-attr]
        for p in parts
    }


async def test_fr_e7_stability_draws_each_image_with_its_own_seed() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=drawn(seed=int(form(request)["seed"])))

    result = await draw(image_provider(handler), n=2)

    assert [(i.data, i.seed) for i in result.images] == [(b"PNG", 5), (b"PNG", 6)]
    assert (result.input_tokens, result.output_tokens) == (0, 2)  # priced per image
    request = seen[0]
    assert request.headers["host"] == "api.stability.ai"
    assert request.url.path == "/v2beta/stable-image/generate/core"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert request.headers["accept"] == "application/json"
    assert form(request) == {
        "prompt": "Soup\r\n--x",
        "aspect_ratio": "4:5",
        "output_format": "png",
        "seed": "5",
    }


@pytest.mark.parametrize(
    ("answer", "code", "retryable"),
    [
        (httpx.Response(200, json=drawn(reason="CONTENT_FILTERED")), "content_filtered", False),
        (httpx.Response(200, json={"errors": [SECRET]}), "invalid_output", False),
        (httpx.Response(200, json=drawn() | {"image": "?"}), "invalid_output", False),
        (httpx.Response(402, json={"errors": [SECRET]}), "http_402", False),
        (httpx.Response(429, json={"errors": [SECRET]}), "http_429", True),
        (httpx.Response(500, text=SECRET), "http_500", True),
    ],
)
async def test_nfr_r4_stability_errors_carry_only_their_code(
    answer: httpx.Response, code: str, retryable: bool
) -> None:
    with pytest.raises(ProviderError) as exc:
        await draw(image_provider(lambda _: answer))
    assert (str(exc.value), exc.value.retryable) == (code, retryable)
    assert exc.value.__cause__ is None


async def test_fr_l2_a_batch_that_fails_halfway_says_what_was_drawn() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429) if form(request)["seed"] == "6" else httpx.Response(200, json=ok)

    ok = drawn()
    with pytest.raises(ProviderError) as exc:
        await draw(image_provider(handler), n=3)
    assert (exc.value.code, exc.value.output_tokens) == ("http_429", 2)


async def test_nfr_r4_a_lost_connection_to_stability_is_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(SECRET, request=request)

    with pytest.raises(ProviderError) as exc:
        await draw(image_provider(handler))
    assert (str(exc.value), exc.value.retryable) == ("connection", True)
