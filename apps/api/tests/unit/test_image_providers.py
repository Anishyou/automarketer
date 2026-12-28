import base64
import importlib
import io
import json
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx2
import openai
import pytest
from PIL import Image
from pydantic import ValidationError

KEY = "sk-test-123"
SECRET = "SECRET-RESPONSE-BODY-TEXT"  # noqa: S105


def base() -> Any:
    return importlib.import_module("app.providers.image.base")


def fake_mod() -> Any:
    return importlib.import_module("app.providers.image.fake")


def openai_mod() -> Any:
    return importlib.import_module("app.providers.image.openai")


def pricing() -> Any:
    return importlib.import_module("app.providers.pricing")


def text_base() -> Any:
    return importlib.import_module("app.providers.text.base")


def spec(**kw: Any) -> Any:
    kw.setdefault("subject", "Ramen bowl")
    return base().PromptSpec(**kw)


def png_b64(colour: str = "red") -> str:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), colour).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def make_provider(handler: Callable[[httpx2.Request], httpx2.Response]) -> Any:
    client = openai.AsyncOpenAI(
        api_key=KEY,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        max_retries=0,
    )
    return openai_mod().OpenAIImageProvider(client)


async def gen(provider: Any, *, n: int = 1, aspect: str = "1:1") -> Any:
    return await provider.generate(
        model="gpt-image-2.6-flare", prompt="P", aspect=aspect, n=n, seed=5
    )


def assert_clean(exc: BaseException, code: str) -> None:
    assert str(exc) == code
    seen: BaseException | None = exc
    while seen is not None:
        assert KEY not in repr(seen)
        assert SECRET not in repr(seen)
        seen = seen.__cause__ or seen.__context__


class TestFR_E3:
    def test_fr_e3_1_prompt_spec_bounds(self) -> None:
        for bad in (
            {"n": 0},
            {"n": 5},
            {"subject": ""},
            {"subject": "x" * 501},
            {"colours": ["red"]},
            {"avoid": ["a"] * 11},
            {"seed": -1},
        ):
            with pytest.raises(ValidationError):
                spec(**bad)

    def test_fr_e3_1_minimal_spec_has_defaults(self) -> None:
        s = base().PromptSpec(subject="Ramen bowl")
        assert (s.aspect, s.n, s.allow_text) == ("1:1", 1, False)

    def test_fr_e3_2_build_prompt_contains_every_part(self) -> None:
        s = spec(
            style="warm film",
            colours=["#FF0000", "#00ff00"],
            must=["steam", "chopsticks"],
            avoid=["people"],
            negative_prompt="blurry",
        )
        out = base().build_prompt(s)
        for part in ("Ramen bowl", "warm film", "#FF0000", "#00ff00", "steam", "chopsticks"):
            assert part in out
        assert "Include:" in out
        assert "Avoid:" in out
        assert "people" in out
        assert "blurry" in out
        assert out == base().build_prompt(s)

    def test_fr_e3_2_text_sentence_depends_on_allow_text(self) -> None:
        off = base().build_prompt(spec(allow_text=False)).lower()
        on = base().build_prompt(spec(allow_text=True)).lower()
        assert "watermark" in off
        assert "watermark" not in on

    def test_fr_e3_2_subject_only_has_no_include_or_avoid(self) -> None:
        out = base().build_prompt(spec())
        assert "Ramen bowl" in out
        assert "Include:" not in out
        assert "Avoid:" not in out

    @pytest.mark.parametrize(
        ("aspect", "ratio"), [("1:1", 1.0), ("4:5", 0.8), ("9:16", 0.5625), ("16:9", 16 / 9)]
    )
    async def test_fr_e3_3_fake_images_seeds_and_proportions(
        self, aspect: str, ratio: float
    ) -> None:
        fake = fake_mod().FakeImageProvider()
        result = await fake.generate(model="fake", prompt="abcdefgh", aspect=aspect, n=3, seed=7)
        assert [i.seed for i in result.images] == [7, 8, 9]
        for i in result.images:
            img = Image.open(io.BytesIO(i.data))
            assert img.format == "PNG"
            assert img.width / img.height == pytest.approx(ratio, rel=0.03)
        assert (result.input_tokens, result.output_tokens) == (2, 0)

    async def test_fr_e3_3_fake_is_deterministic_and_seed_sensitive(self) -> None:
        fake = fake_mod().FakeImageProvider()

        async def go(seed: int | None) -> Any:
            return await fake.generate(model="fake", prompt="p", aspect="1:1", n=2, seed=seed)

        a, b = await go(7), await go(7)
        assert [i.data for i in a.images] == [i.data for i in b.images]
        assert a.images[0].data != a.images[1].data  # seed 7 vs 8
        c, d = await go(None), await go(None)
        assert [i.data for i in c.images] == [i.data for i in d.images]
        assert all(i.seed is not None for i in c.images)

    async def test_fr_e3_3_fake_script_raises_first_and_records_calls(self) -> None:
        err = text_base().ProviderError("http_500", retryable=True)
        fake = fake_mod().FakeImageProvider([err])
        with pytest.raises(text_base().ProviderError):
            await fake.generate(model="fake", prompt="p", aspect="1:1", n=1, seed=None)
        result = await fake.generate(model="fake", prompt="q", aspect="4:5", n=1, seed=3)
        assert len(result.images) == 1
        assert len(fake.calls) == 2
        assert fake.calls[-1] == {
            "model": "fake",
            "prompt": "q",
            "aspect": "4:5",
            "n": 1,
            "seed": 3,
        }

    @pytest.mark.parametrize(
        ("aspect", "size"),
        [("9:16", "1024x1536"), ("16:9", "1536x1024"), ("1:1", "1024x1024"), ("4:5", "1024x1536")],
    )
    async def test_fr_e3_4_openai_request_and_decoding(self, aspect: str, size: str) -> None:
        seen: list[httpx2.Request] = []

        def handler(request: httpx2.Request) -> httpx2.Response:
            seen.append(request)
            data = [{"b64_json": png_b64()}, {"b64_json": png_b64("blue")}]
            usage = {"input_tokens": 11, "output_tokens": 7, "total_tokens": 18}
            return httpx2.Response(200, json={"created": 0, "data": data, "usage": usage})

        result = await gen(make_provider(handler), n=2, aspect=aspect)

        assert len(seen) == 1
        assert seen[0].method == "POST"
        assert seen[0].url.path.endswith("/images/generations")
        body = json.loads(seen[0].content)
        assert (body["model"], body["prompt"], body["n"], body["size"]) == (
            "gpt-image-2.6-flare",
            "P",
            2,
            size,
        )
        assert "seed" not in body
        assert [i.seed for i in result.images] == [None, None]
        assert result.images[0].data == base64.b64decode(png_b64())
        assert (result.input_tokens, result.output_tokens) == (11, 7)

    @pytest.mark.parametrize("masked", [True, False])
    async def test_fr_c4_openai_edit_sends_the_photo_and_its_mask(self, masked: bool) -> None:
        seen: list[httpx2.Request] = []

        def handler(request: httpx2.Request) -> httpx2.Response:
            seen.append(request)
            usage = {"input_tokens": 11, "output_tokens": 7, "total_tokens": 18}
            data = [{"b64_json": png_b64()}]
            return httpx2.Response(200, json={"created": 0, "data": data, "usage": usage})

        result = await make_provider(handler).edit(
            model="gpt-image-2.6-flare",
            prompt="PROMPT",
            image=b"PHOTO",
            mask=b"MASK" if masked else None,
            size=(1536, 1024),
        )

        (request,) = seen
        assert request.url.path.endswith("/images/edits")
        body = request.content
        for part in (b"gpt-image-2.6-flare", b"PROMPT", b"PHOTO", b"1536x1024"):
            assert part in body
        assert (b'name="mask"' in body) is masked
        assert result.images[0].data == base64.b64decode(png_b64())
        assert (result.input_tokens, result.output_tokens) == (11, 7)

    async def test_fr_c4_an_edit_error_carries_no_secret(self) -> None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(400, json={"error": {"message": SECRET}})

        with pytest.raises(text_base().ProviderError) as caught:
            await make_provider(handler).edit(
                model="m", prompt="P", image=b"x", mask=None, size=(1024, 1024)
            )
        assert_clean(caught.value, "http_400")

    @pytest.mark.parametrize(
        ("status", "code", "retryable"),
        [(429, "http_429", True), (500, "http_500", True), (400, "http_400", False)],
    )
    async def test_fr_e3_5_status_errors(self, status: int, code: str, retryable: bool) -> None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(status, json={"error": {"message": SECRET}})

        with pytest.raises(text_base().ProviderError) as exc:
            await gen(make_provider(handler))
        assert (exc.value.code, exc.value.retryable) == (code, retryable)
        assert_clean(exc.value, code)

    @pytest.mark.parametrize(
        ("error", "code"),
        [(httpx2.ConnectError, "connection"), (httpx2.ReadTimeout, "timeout")],
    )
    async def test_fr_e3_5_transport_errors(self, error: Any, code: str) -> None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            raise error(SECRET + KEY, request=request)

        with pytest.raises(text_base().ProviderError) as exc:
            await gen(make_provider(handler))
        assert exc.value.code == code
        assert exc.value.retryable is True
        assert_clean(exc.value, code)

    @pytest.mark.parametrize(
        ("data", "n"),
        [
            ([{"url": "https://x"}], 1),
            ([{"b64_json": "!!not base64!!"}], 1),
            ([{"b64_json": png_b64()}], 2),
        ],
        ids=["missing_b64", "bad_base64", "too_few"],
    )
    async def test_fr_e3_5_invalid_output(self, data: list[dict[str, str]], n: int) -> None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(200, json={"created": 0, "data": data})

        with pytest.raises(text_base().ProviderError) as exc:
            await gen(make_provider(handler), n=n)
        assert exc.value.code == "invalid_output"
        assert exc.value.retryable is False
        assert_clean(exc.value, "invalid_output")

    def test_fr_e3_6_image_prices_and_text_isolation(self) -> None:
        p = pricing()
        assert p.cost_usd(
            "openai", "gpt-image-2.6-flare", 1_000_000, 1_000_000, prices=p.IMAGE_PRICES
        ) == Decimal("35.00000000")
        assert ("openai", "gpt-image-2.6-flare") not in p.PRICES
        with pytest.raises(ValidationError):
            importlib.import_module("app.core.settings").Settings(
                _env_file=None, text_model="gpt-image-2.6-flare"
            )
