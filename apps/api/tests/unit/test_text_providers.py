import importlib
import json
from collections import deque
from collections.abc import Callable
from typing import Any

import httpx2
import openai
import pytest
from pydantic import BaseModel

KEY = "sk-test-123"
BODY_TEXT = "SECRET-RESPONSE-BODY-TEXT"


class Dish(BaseModel):
    name: str
    spice: int


def base() -> Any:
    return importlib.import_module("app.providers.text.base")


def fake_mod() -> Any:
    return importlib.import_module("app.providers.text.fake")


def openai_mod() -> Any:
    return importlib.import_module("app.providers.text.openai")


def completion(content: str | None, usage: dict[str, int] | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": "gpt-6-luna",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ],
    }
    if usage is not None:
        body["usage"] = usage
    return body


def make_provider(handler: Callable[[httpx2.Request], httpx2.Response]) -> Any:
    client = openai.AsyncOpenAI(
        api_key=KEY,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        max_retries=0,
    )
    return openai_mod().OpenAITextProvider(client)


async def call(provider: Any) -> Any:
    return await provider.complete_json(
        model="gpt-6-luna", system="SYS TEXT", prompt="PROMPT TEXT", output=Dish
    )


class TestFR_E7:
    async def test_fr_e7_8_sends_one_json_schema_chat_completion(self) -> None:
        seen: list[httpx2.Request] = []

        def handler(request: httpx2.Request) -> httpx2.Response:
            seen.append(request)
            usage = {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}
            return httpx2.Response(200, json=completion('{"name": "Nori", "spice": 1}', usage))

        provider = make_provider(handler)
        result = await provider.complete_json(
            model="gpt-6.1-terra", system="SYS TEXT", prompt="PROMPT TEXT", output=Dish
        )

        assert len(seen) == 1
        assert seen[0].method == "POST"
        assert seen[0].url.path.endswith("/chat/completions")
        body = json.loads(seen[0].content)
        assert body["model"] == "gpt-6.1-terra"
        assert body["reasoning_effort"] == "low"
        assert body["messages"] == [
            {"role": "system", "content": "SYS TEXT"},
            {"role": "user", "content": "PROMPT TEXT"},
        ]
        fmt = body["response_format"]
        assert fmt["type"] == "json_schema"
        assert fmt["json_schema"]["name"] == "Dish"
        assert fmt["json_schema"]["strict"] is True
        assert set(fmt["json_schema"]["schema"]["properties"]) == {"name", "spice"}
        assert result.text == '{"name": "Nori", "spice": 1}'
        assert result.input_tokens == 11
        assert result.output_tokens == 7

    async def test_fr_c3_sends_a_photo_beside_the_prompt(self) -> None:
        seen: list[httpx2.Request] = []

        def handler(request: httpx2.Request) -> httpx2.Response:
            seen.append(request)
            usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
            return httpx2.Response(200, json=completion("{}", usage))

        await make_provider(handler).complete_json(
            model="gpt-6-luna", system="S", prompt="PROMPT TEXT", output=Dish, image=b"JPEG"
        )
        assert json.loads(seen[0].content)["messages"][1]["content"] == [
            {"type": "text", "text": "PROMPT TEXT"},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,SlBFRw=="}},
        ]

    async def test_fr_e7_8_null_content_returns_empty_text(self) -> None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            usage = {"prompt_tokens": 3, "completion_tokens": 0, "total_tokens": 3}
            return httpx2.Response(200, json=completion(None, usage))

        result = await call(make_provider(handler))
        assert result.text == ""
        assert result.input_tokens == 3

    async def test_fr_e7_8_missing_usage_counts_as_zero_tokens(self) -> None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(200, json=completion("{}"))

        result = await call(make_provider(handler))
        assert (result.input_tokens, result.output_tokens) == (0, 0)

    async def test_fr_e7_10_fake_script_returns_then_raises_and_records_calls(self) -> None:
        err = base().ProviderError("http_503", retryable=True)
        fake = fake_mod().FakeTextProvider(["a", err])

        first = await fake.complete_json(model="fake", system="s", prompt="p", output=Dish)
        assert first.text == "a"
        with pytest.raises(base().ProviderError) as exc:
            await fake.complete_json(model="fake", system="s2", prompt="p2", output=Dish)
        assert exc.value is err
        assert fake.calls == [
            {"model": "fake", "system": "s", "prompt": "p", "output": "Dish"},
            {"model": "fake", "system": "s2", "prompt": "p2", "output": "Dish"},
        ]

    async def test_fr_e7_10_empty_script_without_canned_entry_raises_lookup_error(self) -> None:
        fake = fake_mod().FakeTextProvider()
        with pytest.raises(LookupError) as exc:
            await fake.complete_json(model="fake", system="s", prompt="p", output=Dish)
        assert "Dish" in str(exc.value)

    async def test_fr_e7_10_empty_script_falls_back_to_canned_output(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(fake_mod().CANNED, "Dish", '{"name": "Canned", "spice": 0}')
        fake = fake_mod().FakeTextProvider()
        result = await fake.complete_json(model="fake", system="s", prompt="p", output=Dish)
        assert result.text == '{"name": "Canned", "spice": 0}'

    async def test_fr_e7_10_token_counts_are_a_quarter_of_the_characters(self) -> None:
        fake = fake_mod().FakeTextProvider(["x" * 41])
        result = await fake.complete_json(
            model="fake", system="s" * 30, prompt="p" * 11, output=Dish
        )
        assert result.input_tokens == (30 + 11) // 4
        assert result.output_tokens == 41 // 4

    def test_fr_e7_10_script_is_a_deque_and_canned_holds_json_text(self) -> None:
        assert isinstance(fake_mod().FakeTextProvider(["a"]).script, deque)
        # A value is JSON text, or a function of the output class giving it (FR-D3 calendar ideas).
        values = fake_mod().CANNED.values()
        assert all(isinstance(json.loads(v), dict) for v in values if isinstance(v, str))
        assert all(isinstance(v, str) or callable(v) for v in values)


class TestNFR_R4:
    @pytest.mark.parametrize(
        ("status", "code", "retryable"),
        [
            (429, "http_429", True),
            (500, "http_500", True),
            (503, "http_503", True),
            (400, "http_400", False),
            (401, "http_401", False),
        ],
    )
    async def test_nfr_r4_9_status_errors_map_to_provider_error(
        self, status: int, code: str, retryable: bool
    ) -> None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(status, json={"error": {"message": BODY_TEXT}})

        with pytest.raises(base().ProviderError) as exc:
            await call(make_provider(handler))
        assert exc.value.code == code
        assert exc.value.retryable is retryable
        assert KEY not in str(exc.value)
        assert BODY_TEXT not in str(exc.value)
        assert BODY_TEXT not in repr(exc.value)

    async def test_nfr_r4_9_connect_error_is_a_retryable_connection_error(self) -> None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            raise httpx2.ConnectError("boom " + KEY, request=request)

        with pytest.raises(base().ProviderError) as exc:
            await call(make_provider(handler))
        assert exc.value.code == "connection"
        assert exc.value.retryable is True
        assert KEY not in str(exc.value)

    async def test_nfr_r4_9_read_timeout_is_a_retryable_timeout(self) -> None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            raise httpx2.ReadTimeout("slow " + KEY, request=request)

        with pytest.raises(base().ProviderError) as exc:
            await call(make_provider(handler))
        assert exc.value.code == "timeout"
        assert exc.value.retryable is True
        assert KEY not in str(exc.value)

    def test_nfr_r4_9_provider_error_message_is_the_code_only(self) -> None:
        err = base().ProviderError("http_503", retryable=True)
        assert str(err) == "http_503"
        assert err.code == "http_503"
        assert err.retryable is True
