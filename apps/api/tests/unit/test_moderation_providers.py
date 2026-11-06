import base64
import importlib
import io
import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx2
import openai
import pytest
import structlog
from PIL import Image

KEY = "sk-test-123"
SECRET = "SECRET-RESPONSE-BODY-TEXT"  # noqa: S105
CATS = [
    "harassment",
    "harassment/threatening",
    "hate",
    "hate/threatening",
    "illicit",
    "illicit/violent",
    "self-harm",
    "self-harm/instructions",
    "self-harm/intent",
    "sexual",
    "sexual/minors",
    "violence",
    "violence/graphic",
]


def mod(name: str) -> Any:
    return importlib.import_module(f"app.providers.moderation.{name}")


def text_base() -> Any:
    return importlib.import_module("app.providers.text.base")


def png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, "PNG")
    return buf.getvalue()


def make_provider(handler: Callable[[httpx2.Request], httpx2.Response]) -> Any:
    client = openai.AsyncOpenAI(
        api_key=KEY,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        max_retries=0,
    )
    return mod("openai").OpenAIModerationProvider(client)


def response(flagged: list[str]) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "modr-1",
            "model": "omni-moderation-latest",
            "results": [
                {
                    "flagged": bool(flagged),
                    "categories": {c: c in flagged for c in CATS},
                    "category_scores": {c: 0.9 if c in flagged else 0.0 for c in CATS},
                    "category_applied_input_types": {c: ["text"] for c in CATS},
                }
            ],
        },
    )


@pytest.fixture
def json_logging() -> Iterator[None]:
    importlib.import_module("app.core.logging").configure_logging("INFO")
    yield
    structlog.reset_defaults()


class TestNFR_S10:
    async def test_nfr_s10_12_posts_text_part_and_maps_flagged(self) -> None:
        seen: list[httpx2.Request] = []

        def handler(request: httpx2.Request) -> httpx2.Response:
            seen.append(request)
            return response(["violence"])

        result = await make_provider(handler).moderate(text="hello there")
        assert seen[0].url.path.endswith("/moderations")
        body = json.loads(seen[0].content)
        assert body["model"] == "omni-moderation-latest"
        assert body["input"] == [{"type": "text", "text": "hello there"}]
        assert result == mod("base").ModerationResult(True, ["violence"])

    async def test_nfr_s10_12_posts_png_as_data_url(self) -> None:
        seen: list[httpx2.Request] = []

        def handler(request: httpx2.Request) -> httpx2.Response:
            seen.append(request)
            return response([])

        result = await make_provider(handler).moderate(image=png())
        (part,) = json.loads(seen[0].content)["input"]
        assert part["type"] == "image_url"
        assert part["image_url"]["url"].startswith("data:image/png;base64,")
        assert part["image_url"]["url"].split(",", 1)[1] == base64.b64encode(png()).decode()
        assert result.flagged is False
        assert result.categories == []

    async def test_nfr_s10_12_500_is_retryable_and_leaks_nothing(
        self, json_logging: None, capsys: pytest.CaptureFixture[str]
    ) -> None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(500, json={"error": {"message": SECRET}})

        with pytest.raises(text_base().ProviderError) as exc:
            await make_provider(handler).moderate(text="hi")
        assert (exc.value.code, exc.value.retryable) == ("http_500", True)
        seen: BaseException | None = exc.value
        while seen is not None:
            assert SECRET not in repr(seen)
            assert KEY not in repr(seen)
            seen = seen.__cause__ or seen.__context__
        out = capsys.readouterr()
        assert SECRET not in out.out + out.err

    async def test_nfr_s10_6_fake_returns_result_or_raises_and_records_calls(self) -> None:
        fake = mod("fake").FakeModerationProvider()
        assert (await fake.moderate(text="x")).flagged is False
        assert fake.calls
        err = text_base().ProviderError("http_500", retryable=True)
        with pytest.raises(text_base().ProviderError):
            await mod("fake").FakeModerationProvider(err).moderate(text="x")

    async def test_nfr_s10_12_non_image_bytes_fail_without_a_request(self) -> None:
        seen: list[httpx2.Request] = []

        def handler(request: httpx2.Request) -> httpx2.Response:
            seen.append(request)
            return response([])

        with pytest.raises(text_base().ProviderError) as exc:
            await make_provider(handler).moderate(image=b"not an image")
        assert exc.value.code == "unsupported_image"
        assert seen == []
