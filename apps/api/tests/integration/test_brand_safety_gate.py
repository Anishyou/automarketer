import asyncio
import importlib
import io
import json
from collections.abc import Callable
from typing import Any

import httpx
from PIL import Image
from sqlalchemy import text

from tests.conftest import Committed

PUB = "93.184.216.34"


def gate() -> Any:
    return importlib.import_module("app.services.compliance.gate")


def fake_text() -> Any:
    return importlib.import_module("app.providers.text.fake")


def mod_base() -> Any:
    return importlib.import_module("app.providers.moderation.base")


def provider_error(code: str = "http_500") -> Any:
    return importlib.import_module("app.providers.text.base").ProviderError(code, retryable=True)


def png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, "PNG")
    return buf.getvalue()


def profile(vertical: str = "restaurant", competitors: list[str] | None = None) -> Any:
    brands = importlib.import_module("app.domain.brands")
    data = json.loads(fake_text().CANNED["BrandProfile"])
    data["industry"]["value"]["vertical"] = vertical
    data["competitors"]["value"] = competitors or []
    return brands.BrandProfile.model_validate(data)


def registry(committed: Committed, script: Any = (), moderation: Any = "default") -> Any:
    reg = importlib.import_module("app.providers.registry")
    if moderation == "default":
        moderation = importlib.import_module(
            "app.providers.moderation.fake"
        ).FakeModerationProvider()
    return reg.ProviderRegistry(
        committed.engine,
        text_providers={"fake": fake_text().FakeTextProvider(script)},
        default=reg.Route("fake", "fake"),
        moderation=moderation,
    )


class Net:
    """A SafeHttpClient on a fake resolver and a MockTransport that records requests."""

    def __init__(
        self,
        responder: Callable[[httpx.Request], httpx.Response] | None = None,
        hosts: dict[str, list[str]] | None = None,
    ) -> None:
        self.requests: list[httpx.Request] = []
        self.responder = responder or (lambda r: httpx.Response(200))
        self.hosts = hosts or {"example.com": [PUB], "b.example.com": [PUB]}

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.responder(request)

    def client(self) -> Any:
        sh = importlib.import_module("app.core.safe_http")

        async def resolver(host: str, port: int) -> list[str]:
            return self.hosts[host]

        return sh.SafeHttpClient(
            resolver=resolver, transport=httpx.MockTransport(self.handler), min_host_interval=0
        )


async def run(
    committed: Committed,
    body: str,
    *,
    vertical: str = "restaurant",
    competitors: list[str] | None = None,
    platform: str = "instagram",
    reg: Any = None,
    net: Net | None = None,
    **kw: Any,
) -> list[Any]:
    async with (net or Net()).client() as http:
        flags: list[Any] = await gate().check(
            reg or registry(committed),
            http,
            workspace_id=committed.workspace_id,
            profile=profile(vertical, competitors),
            platform=platform,
            text=body,
            **kw,
        )
    return flags


def keys(flags: list[Any]) -> list[str]:
    return [f.key for f in flags]


async def usage_count(committed: Committed) -> int:
    async with committed.engine.connect() as conn:
        result = await conn.execute(
            text("SELECT count(*) FROM usage_records WHERE workspace_id = :w"),
            {"w": committed.workspace_id},
        )
        return int(result.scalar_one())


class TestFR_E9:
    async def test_fr_e9_1_nightlife_without_age_wording_blocks(self, committed: Committed) -> None:
        body = "Big night Friday, doors at 10"
        assert "block:alcohol_age_wording" in keys(await run(committed, body, vertical="nightlife"))
        ok = await run(committed, body + ", 18+ only", vertical="nightlife")
        assert "block:alcohol_age_wording" not in keys(ok)

    async def test_fr_e9_2_other_verticals(self, committed: Committed) -> None:
        body = "Big night Friday, doors at 10"
        assert "block:alcohol_age_wording" not in keys(await run(committed, body))
        flags = await run(committed, "This serum cures acne", vertical="health")
        (cure,) = [f for f in flags if f.key == "block:health_cure_claim"]
        assert cure.match == "cures"
        salon = await run(committed, "Fresh manicure today", vertical="salon")
        assert "block:health_cure_claim" not in keys(salon)

    async def test_fr_e9_3_engagement_bait_and_ai_label(self, committed: Committed) -> None:
        assert "warn:engagement_bait" in keys(
            await run(committed, "Tag a friend!", platform="facebook")
        )
        assert "warn:engagement_bait" not in keys(await run(committed, "Tag a friend!"))
        GateImage = gate().GateImage
        ai = [GateImage(png(), ai_generated=True)]
        real = [GateImage(png(), ai_generated=False)]
        assert "warn:ai_media_label" in keys(await run(committed, "Lunch", images=ai))
        assert "warn:ai_media_label" not in keys(await run(committed, "Lunch", images=real))


class TestFR_E5:
    async def test_fr_e5_an_invisible_banned_word_matches_nothing(
        self, committed: Committed
    ) -> None:
        words = ["\u200b", "\xad \ufeff", "\u200b cheap"]
        assert await run(committed, "Ramen tonight", banned_words=words) == []
        (banned,) = await run(committed, "Cheap eats tonight", banned_words=words)
        assert banned.key == "block:banned_word"

    async def test_fr_e5_6_banned_word_competitor_and_hashtags(self, committed: Committed) -> None:
        flags = await run(committed, "Cheap eats tonight", banned_words=["cheap"])
        (banned,) = [f for f in flags if f.key == "block:banned_word"]
        assert banned.match == "cheap"
        flags = await run(committed, "Better than Sushi Co", competitors=["Sushi Co"])
        assert "warn:competitor_name" in keys(flags)
        twenty = [f"#t{i}" for i in range(20)]
        for platform, most in (("instagram", 5), ("facebook", 15)):
            for n, warned in ((most, False), (most + 1, True)):
                flags = await run(committed, "Lunch", platform=platform, hashtags=twenty[:n])
                assert ("warn:hashtag_count" in keys(flags)) is warned

    async def test_fr_e5_7_unsupported_claim(self, committed: Committed) -> None:
        script = [
            json.dumps(
                {
                    "claims": [
                        {"quote": "best in town", "reason": "no evidence"},
                        {"quote": "not in text", "reason": "x"},
                    ]
                }
            )
        ]
        flags = await run(committed, "The best in town ramen", reg=registry(committed, script))
        claims = [f for f in flags if f.code == "unsupported_claim"]
        assert [(f.key, f.match) for f in claims] == [("warn:unsupported_claim", "best in town")]
        assert await usage_count(committed) == 1

    async def test_fr_e5_7_claim_check_failure_is_a_flag(self, committed: Committed) -> None:
        reg = registry(committed, [provider_error(), provider_error()])
        flags = await run(committed, "The best in town ramen", reg=reg)
        assert keys(flags).count("warn:claims_check_failed") == 1

    async def test_fr_e5_7_default_canned_has_no_claim_flag(self, committed: Committed) -> None:
        assert fake_text().CANNED["ClaimCheck"] == '{"claims": []}'
        flags = await run(committed, "The best in town ramen")
        assert not [f for f in flags if f.code in ("unsupported_claim", "claims_check_failed")]

    async def test_fr_e5_8_links(self, committed: Committed) -> None:
        def responder(r: httpx.Request) -> httpx.Response:
            path = r.url.path
            if path == "/gone":
                return httpx.Response(404)
            if path == "/moved":
                return httpx.Response(301, headers={"location": "https://b.example.com/ok"})
            if path == "/slow":
                raise httpx.ReadTimeout("slow", request=r)
            return httpx.Response(200)

        net = Net(
            responder, {"example.com": [PUB], "b.example.com": [PUB], "int.test": ["10.0.0.1"]}
        )
        ok = await run(committed, "See https://example.com/ok", net=net)
        assert "warn:link_unreachable" not in keys(ok)
        for url, expect in [
            ("https://example.com/gone", True),
            ("https://example.com/moved", False),
            ("https://int.test/x", True),
            ("https://example.com/slow", True),
        ]:
            flags = await run(committed, f"See {url}", net=net)
            hit = [f for f in flags if f.key == "warn:link_unreachable"]
            assert bool(hit) is expect, url
            if expect:
                assert hit[0].match == url
        assert {r.method for r in net.requests} == {"HEAD"}

    async def test_fr_e5_8_only_five_links_are_checked(self, committed: Committed) -> None:
        net = Net()
        body = " ".join(f"https://example.com/p{i}" for i in range(7))
        flags = await run(committed, body, net=net)
        assert keys(flags).count("warn:too_many_links") == 1
        assert [r.method for r in net.requests] == ["HEAD"] * 5

    async def test_fr_e5_8_malformed_link_host_is_a_flag(self, committed: Committed) -> None:
        net = Net()
        sh = importlib.import_module("app.core.safe_http")
        label = "a" * 64
        body = f"Menu at https://a..b.com/menu and https://{label}.com/"
        # The default resolver: getaddrinfo's IDNA encode raises UnicodeError for these hosts.
        async with sh.SafeHttpClient(
            transport=httpx.MockTransport(net.handler), min_host_interval=0
        ) as http:
            flags = await gate().check(
                registry(committed),
                http,
                workspace_id=committed.workspace_id,
                profile=profile(),
                platform="instagram",
                text=body,
            )
        hits = [f.match for f in flags if f.key == "warn:link_unreachable"]
        assert hits == ["https://a..b.com/menu", f"https://{label}.com/"]
        assert net.requests == []

    async def test_fr_e5_8_trailing_punctuation_is_not_part_of_a_link(
        self, committed: Committed
    ) -> None:
        net = Net(lambda r: httpx.Response(200 if r.url.path in ("/", "/menu", "/book") else 404))
        body = "Menu at https://example.com/menu. Book: https://example.com/book, or https://example.com!"
        flags = await run(committed, body, net=net)
        assert "warn:link_unreachable" not in keys(flags)
        assert sorted(r.url.path for r in net.requests) == ["/", "/book", "/menu"]

    async def test_fr_e5_9_clean_post_has_no_flags_and_is_stable(
        self, committed: Committed
    ) -> None:
        tags = [f"#tag{i}" for i in range(5)]
        first = await run(committed, "Fresh hand rolls at lunch today", hashtags=tags)
        second = await run(committed, "Fresh hand rolls at lunch today", hashtags=tags)
        assert first == []
        assert first == second
        await asyncio.sleep(0)


class TestNFR_S10:
    async def test_nfr_s10_10_flagged_text_and_image_block(self, committed: Committed) -> None:
        fmod = importlib.import_module("app.providers.moderation.fake")
        flagged = fmod.FakeModerationProvider(mod_base().ModerationResult(True, ["violence"]))
        reg = registry(committed, moderation=flagged)
        flags = await run(
            committed, "Lunch", reg=reg, images=[gate().GateImage(png(), ai_generated=False)]
        )
        for key in ("block:moderation_text", "block:moderation_image"):
            (flag,) = [f for f in flags if f.key == key]
            assert "violence" in flag.message

    async def test_nfr_s10_10_provider_error_or_missing_provider_blocks(
        self, committed: Committed
    ) -> None:
        fmod = importlib.import_module("app.providers.moderation.fake")
        for moderation in (fmod.FakeModerationProvider(provider_error()), None):
            reg = registry(committed, moderation=moderation)
            flags = await run(committed, "Lunch", reg=reg)
            assert keys(flags).count("block:moderation_failed") == 1
