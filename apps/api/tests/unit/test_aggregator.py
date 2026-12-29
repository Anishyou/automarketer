"""The aggregator contract (FR-H8): fixtures, AggregatorClient, FakeAggregator, AggregatorPublisher
validation and media routing. The build's modules are imported at call time."""

import copy
import importlib
import json
import os
import re
import socket
import subprocess
import sys
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from structlog.testing import capture_logs

from app.core.settings import Settings
from tests.helpers import ASSET_ID, BRAND_ID, WS_ID, storage_mod

API_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = API_ROOT / "tests" / "fixtures" / "aggregator"
REQUIRED = {
    "create_profile",
    "connect_url",
    "linked_accounts",
    "post_instagram",
    "post_facebook",
    "post_gbp",
    "post_linkedin",
    "post_repeat_key",
    "error_not_linked",
    "error_media",
    "error_text",
    "error_unknown_code",
    "error_rate_limited",
    "error_unauthorized",
    "error_unauthorized_mapped_code",
    "error_server",
    "error_server_create_profile",
    "create_profile_bad_body",
}
PUB = "93.184.216.34"
BASE = "https://aggregator.example"
VARIANT_ID = uuid.UUID("0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5e")
MiB = 1024 * 1024


def mod(name: str) -> Any:
    return importlib.import_module(name)


def agg(name: str = "") -> Any:
    """app.providers.aggregator[.<name>]."""
    return mod("app.providers.aggregator" + (f".{name}" if name else ""))


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    return data


def all_fixtures() -> list[str]:
    return sorted(p.stem for p in FIXTURES.glob("*.json"))


def fake_fixtures() -> list[str]:
    return [n for n in all_fixtures() if load(n)["fake"] is True]


async def resolve(host: str, port: int) -> list[str]:
    if host in ("aggregator.example", "elsewhere.example"):
        return [PUB]
    raise socket.gaierror(f"no such host {host}")


class Replay:
    """A MockTransport handler: records every request and answers with `answer` (a response or
    an exception to raise), whatever was asked."""

    def __init__(self, answer: httpx.Response | Exception) -> None:
        self.answer = answer
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def response_of(fixture: dict[str, Any]) -> httpx.Response:
    r = fixture["response"]
    if "json" in r:
        return httpx.Response(r["status"], json=r["json"])
    return httpx.Response(r["status"], text=r["body"], headers={"content-type": r["content_type"]})


def client(handler: Callable[[httpx.Request], httpx.Response], **kwargs: Any) -> Any:
    kwargs.setdefault("resolver", resolve)
    return agg("client").AggregatorClient(
        BASE,
        "test-api-key",
        domain="automarketer",
        private_key="test-private-key",
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def normalise(result: Any) -> Any:
    if hasattr(result, "remote_id"):
        return {"remote_id": result.remote_id, "url": result.url}
    if isinstance(result, dict):
        return dict(result)
    return result


async def outcome(c: Any, call: str, args: dict[str, Any]) -> dict[str, Any]:
    """The fixture `expect` form of what the client call did."""
    errors = agg("client")
    try:
        result = await getattr(c, call)(**args)
    except errors.AggregatorInDoubt as exc:
        assert (exc.code, exc.status) == ("aggregator_in_doubt", 502)
        assert exc.message == "The publishing partner did not confirm the post."
        return {"in_doubt": True}
    except errors.AggregatorError as exc:
        assert exc.status == 502
        return {"error": {"code": exc.code, "retryable": exc.retryable}}
    return {"result": normalise(result)}


async def replay(
    name: str, answer: httpx.Response | Exception | None = None, **arg_changes: Any
) -> tuple[dict[str, Any], Replay]:
    fixture = load(name)
    rec = Replay(response_of(fixture) if answer is None else answer)
    args = fixture["args"] | arg_changes
    return await outcome(client(rec), fixture["call"], args), rec


def ig_response(**changes: Any) -> httpx.Response:
    body = copy.deepcopy(load("post_instagram")["response"]["json"])
    body.update(changes)
    return httpx.Response(200, json=body)


def in_doubt_cases() -> dict[str, httpx.Response]:
    big = b'{"status": "success", "id": "x", "pad": "' + b"a" * (256 * 1024) + b'"}'
    return {
        "408": httpx.Response(408),
        "503": httpx.Response(503),
        "over_256_kib": httpx.Response(200, content=big),
        "text_html": httpx.Response(
            200, text="<html>ok</html>", headers={"content-type": "text/html"}
        ),
        "status_error": ig_response(status="error"),
        "id_empty": ig_response(id=""),
        "id_201_chars": ig_response(id="a" * 201),
        "id_newline": ig_response(id="abc\ndef"),
    }


def walk_strings(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in [k, *walk_strings(v)]]
    if isinstance(value, list):
        return [s for v in value for s in walk_strings(v)]
    return [value] if isinstance(value, str) else []


def shape(value: Any) -> Any:
    """Keys and value types, recursively; a list is the set of its elements' shapes."""
    if isinstance(value, dict):
        return {k: shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return sorted({json.dumps(shape(v), sort_keys=True) for v in value})
    return type(value).__name__


class TestFR_H8:
    # AC 1: the fixtures
    def test_fr_h8_1_fixtures_cover_the_minimum_set(self) -> None:
        assert set(all_fixtures()) >= REQUIRED

    @pytest.mark.parametrize("name", sorted(REQUIRED))
    def test_fr_h8_1_fixtures_have_every_part(self, name: str) -> None:
        fixture = load(name)
        assert {"call", "request", "response", "expect", "fake"} <= set(fixture)
        assert fixture["call"] in {"create_profile", "connect_url", "linked_accounts", "post"}
        assert {"method", "path", "headers", "json"} <= set(fixture["request"])
        response = fixture["response"]
        assert isinstance(response["status"], int)
        assert "json" in response or {"body", "content_type"} <= set(response)
        assert len(fixture["expect"]) == 1
        assert set(fixture["expect"]) <= {"result", "error", "in_doubt"}
        if "error" in fixture["expect"]:
            assert set(fixture["expect"]["error"]) == {"code", "retryable"}
        assert isinstance(fixture["fake"], bool)
        if fixture["fake"]:
            assert "json" in response  # the fake answers JSON

    @pytest.mark.parametrize("name", sorted(REQUIRED))
    def test_fr_h8_1_fixtures_hold_only_placeholder_secrets(self, name: str) -> None:
        fixture = load(name)
        headers = fixture["request"]["headers"]
        assert headers["Authorization"] == "Bearer test-api-key"
        assert headers.get("Profile-Key", "test-profile-key") == "test-profile-key"
        body = fixture["request"]["json"] or {}
        assert body.get("privateKey", "test-private-key") == "test-private-key"
        assert body.get("profileKey", "test-profile-key") == "test-profile-key"
        assert all(u.startswith("https://media.example/") for u in body.get("mediaUrls", []))
        answer = fixture["response"].get("json") or {}
        assert answer.get("profileKey", "test-profile-key") == "test-profile-key"
        for text in walk_strings(fixture):
            assert not re.search(r"[A-Za-z0-9+/]{32,}", text), text
            assert not re.search(r"\b(sk|pk|rk)[-_][A-Za-z0-9]{6,}", text), text

    # AC 2: AggregatorClient against every fixture
    @pytest.mark.parametrize("name", sorted(REQUIRED))
    async def test_fr_h8_2_contract_client_sends_the_fixture_request(self, name: str) -> None:
        fixture = load(name)
        got, rec = await replay(name)
        assert got == fixture["expect"]
        [request] = rec.requests
        want = fixture["request"]
        assert request.method == want["method"]
        assert request.url.path == want["path"]
        assert request.headers["host"] == "aggregator.example"
        assert request.headers.get("authorization") == want["headers"]["Authorization"]
        assert request.headers.get("profile-key") == want["headers"].get("Profile-Key")
        if want["json"] is None:
            assert request.content == b""
        else:
            assert json.loads(request.content) == want["json"]

    @pytest.mark.parametrize("status", [307, 308])
    async def test_fr_h8_2_contract_post_redirect_is_in_doubt_and_not_followed(
        self, status: int
    ) -> None:
        answer = httpx.Response(status, headers={"location": "https://elsewhere.example/x"})
        got, rec = await replay("post_instagram", answer)
        assert got == {"in_doubt": True}
        assert [r.headers["host"] for r in rec.requests] == ["aggregator.example"]

    @pytest.mark.parametrize("case", ["408", "503", "over_256_kib", "text_html", "status_error"])
    async def test_fr_h8_2_contract_post_unconfirmed_responses_are_in_doubt(
        self, case: str
    ) -> None:
        got, _ = await replay("post_instagram", in_doubt_cases()[case])
        assert got == {"in_doubt": True}

    @pytest.mark.parametrize("case", ["id_empty", "id_201_chars", "id_newline"])
    async def test_fr_h8_2_contract_post_bad_ids_are_in_doubt(self, case: str) -> None:
        got, _ = await replay("post_instagram", in_doubt_cases()[case])
        assert got == {"in_doubt": True}

    async def test_fr_h8_2_contract_post_id_of_200_chars_succeeds(self) -> None:
        got, _ = await replay("post_instagram", ig_response(id="a" * 200))
        assert got["result"]["remote_id"] == "a" * 200

    @pytest.mark.parametrize(
        "post_url", ["javascript:x", "https://www.instagram.com/p/" + "a" * 2030]
    )
    async def test_fr_h8_2_contract_post_bad_post_url_succeeds_without_url(
        self, post_url: str
    ) -> None:
        body = copy.deepcopy(load("post_instagram")["response"]["json"])
        body["postIds"][0]["postUrl"] = post_url
        assert len("https://www.instagram.com/p/" + "a" * 2030) > 2048
        got, _ = await replay("post_instagram", httpx.Response(200, json=body))
        assert got == {"result": {"remote_id": "test-post-ig", "url": None}}

    async def test_fr_h8_2_contract_post_url_comes_from_the_sent_platform(self) -> None:
        body = copy.deepcopy(load("post_instagram")["response"]["json"])
        body["postIds"].insert(
            0,
            {
                "platform": "facebook",
                "status": "success",
                "id": "x",
                "postUrl": "https://www.facebook.com/x",
            },
        )
        got, _ = await replay("post_instagram", httpx.Response(200, json=body))
        assert got["result"]["url"] == "https://www.instagram.com/p/test-post-ig/"

    async def test_fr_h8_2_contract_post_unknown_error_code_is_platform_rejected(self) -> None:
        got, _ = await replay("error_unknown_code")
        assert got == {"error": {"code": "platform_rejected", "retryable": False}}
        body = {"status": "error", "errors": [{"platform": "instagram", "code": "156"}]}
        got, _ = await replay("post_instagram", httpx.Response(400, json=body))
        assert got == {"error": {"code": "platform_rejected", "retryable": False}}
        got, _ = await replay("post_instagram", httpx.Response(400, text="nope"))
        assert got == {"error": {"code": "platform_rejected", "retryable": False}}

    async def test_fr_h8_2_contract_post_401_with_a_mapped_code_is_aggregator_auth(self) -> None:
        body = load("error_not_linked")["response"]["json"]
        got, _ = await replay("post_instagram", httpx.Response(401, json=body))
        assert got == {"error": {"code": "aggregator_auth", "retryable": True}}

    async def test_fr_h8_2_contract_post_timeout_is_in_doubt(self) -> None:
        got, _ = await replay("post_instagram", httpx.ReadTimeout("slow"))
        assert got == {"in_doubt": True}

    async def test_fr_h8_2_contract_post_dns_failure_is_unavailable(self) -> None:
        async def nowhere(host: str, port: int) -> list[str]:
            raise socket.gaierror(host)

        rec = Replay(httpx.Response(200))
        fixture = load("post_instagram")
        got = await outcome(client(rec, resolver=nowhere), "post", fixture["args"])
        assert got == {"error": {"code": "aggregator_unavailable", "retryable": True}}
        assert rec.requests == []

    @pytest.mark.parametrize("name", ["create_profile", "connect_url", "linked_accounts"])
    @pytest.mark.parametrize(
        "answer",
        [
            httpx.Response(502, text="bad gateway"),
            httpx.ReadTimeout("slow"),
            httpx.Response(200, text="not json"),
            httpx.Response(200, json={"status": "error"}),
            httpx.Response(302, headers={"location": "https://elsewhere.example/"}),
            httpx.Response(404, json={}),
        ],
        ids=["5xx", "timeout", "not_json", "status_error", "3xx", "404"],
    )
    async def test_fr_h8_2_contract_other_calls_fail_unavailable(
        self, name: str, answer: httpx.Response | Exception
    ) -> None:
        got, rec = await replay(name, answer)
        assert got == {"error": {"code": "aggregator_unavailable", "retryable": True}}
        assert len(rec.requests) == 1

    @pytest.mark.parametrize("name", ["create_profile", "connect_url", "linked_accounts"])
    async def test_fr_h8_2_contract_other_calls_map_auth_and_rate_limits(self, name: str) -> None:
        got, _ = await replay(name, httpx.Response(403, json={}))
        assert got == {"error": {"code": "aggregator_auth", "retryable": True}}
        got, _ = await replay(name, httpx.Response(429, json={}))
        assert got == {"error": {"code": "rate_limited", "retryable": True}}

    @pytest.mark.parametrize("key", ["bad\r\nkey", "", "a" * 129, "has space"])
    async def test_fr_h8_2_contract_create_profile_rejects_a_bad_profile_key(
        self, key: str
    ) -> None:
        body = load("create_profile")["response"]["json"] | {"profileKey": key}
        got, _ = await replay("create_profile", httpx.Response(200, json=body))
        assert got == {"error": {"code": "aggregator_unavailable", "retryable": True}}

    @pytest.mark.parametrize(
        "url", ["javascript:alert(1)", "/relative", "https://partner.example/\r\nx", "x" * 10]
    )
    async def test_fr_h8_2_contract_connect_url_rejects_a_bad_url(self, url: str) -> None:
        body = load("connect_url")["response"]["json"] | {"url": url}
        got, _ = await replay("connect_url", httpx.Response(200, json=body))
        assert got == {"error": {"code": "aggregator_unavailable", "retryable": True}}

    async def test_fr_h8_2_contract_linked_accounts_cleans_handles(self) -> None:
        got, _ = await replay("linked_accounts")
        assert got == {
            "result": {"instagram": "nori.kitchen", "facebook": None, "gbp": "Nori Kitchen Paris"}
        }
        body = {
            "activeSocialAccounts": ["instagram", 7, None, "tiktok", "gmb"],
            "displayNames": [
                {"platform": "instagram", "username": "\u200b\u0007"},
                {"platform": "gmb", "username": "g" * 250},
                {"platform": "gmb", "username": "second"},
            ],
        }
        got, _ = await replay("linked_accounts", httpx.Response(200, json=body))
        assert got == {"result": {"instagram": None, "gbp": "g" * 200}}

    def test_fr_h8_2_contract_the_link_ends_the_text_where_there_is_no_link_field(self) -> None:
        post_text, link = agg().post_text, "https://nori.example"
        for platform in ("facebook", "linkedin"):
            assert post_text(platform, "Hi", None) == "Hi"
            assert post_text(platform, "Hi", link) == f"Hi\n\n{link}"
        for platform in ("instagram", "gbp"):
            assert post_text(platform, "Hi", link) == "Hi"

    # AC 3: FakeAggregator against the fake fixtures
    async def fake_setup(self) -> tuple[Any, Any, str, str]:
        """A fake-mode client, its fake, a profile key the fake made, and the fake's bearer."""
        c = agg().build_aggregator(Settings(_env_file=None))
        fake = c.fake
        assert fake is not None
        key = await c.create_profile(str(BRAND_ID))
        assert re.fullmatch(r"fake-profile-[0-9a-f]+", key)
        bearer = fake.requests[-1].headers["authorization"]
        return c, fake, key, bearer

    async def send(self, fake: Any, request: dict[str, Any]) -> httpx.Response:
        async with httpx.AsyncClient(
            transport=fake.transport, base_url="https://aggregator.fake.invalid"
        ) as http:
            return await http.request(
                request["method"],
                request["path"],
                headers=request["headers"],
                json=request["json"],
            )

    @pytest.mark.parametrize("name", sorted(n for n in REQUIRED if load(n)["fake"]))
    async def test_fr_h8_3_fake_answers_like_the_fixture(self, name: str) -> None:
        _, fake, key, bearer = await self.fake_setup()
        fixture = load(name)
        request = json.loads(json.dumps(fixture["request"]).replace("test-profile-key", key))
        request["headers"]["Authorization"] = bearer
        if name == "error_not_linked":
            fake.linked[key] = {"instagram": "nori"}  # the post is for Facebook
        if name == "error_unauthorized":
            request["headers"]["Authorization"] = bearer + "-wrong"
        response = await self.send(fake, request)
        if name == "post_repeat_key":
            again = await self.send(fake, request)
            assert again.status_code == response.status_code
            assert again.json() == response.json()
        assert response.status_code == fixture["response"]["status"]
        assert shape(response.json()) == shape(fixture["response"]["json"])

    def test_fr_h8_3_fake_fixtures_are_the_ones_the_fake_can_answer(self) -> None:
        assert set(fake_fixtures()) >= {
            "create_profile",
            "connect_url",
            "linked_accounts",
            "post_instagram",
            "post_facebook",
            "post_gbp",
            "post_linkedin",
            "post_repeat_key",
            "error_not_linked",
            "error_unauthorized",
        }

    async def test_fr_h8_3_fake_unknown_profile_key_is_not_linked(self) -> None:
        _, fake, _, bearer = await self.fake_setup()
        fixture = load("post_instagram")
        request = copy.deepcopy(fixture["request"])
        request["headers"]["Authorization"] = bearer  # Profile-Key stays test-profile-key
        response = await self.send(fake, request)
        not_linked = load("error_not_linked")["response"]
        assert response.status_code == not_linked["status"]
        assert shape(response.json()) == shape(not_linked["json"])
        assert response.json()["errors"][0]["code"] == not_linked["json"]["errors"][0]["code"]

    async def test_fr_h8_3_fake_same_key_posts_once_and_a_new_key_posts_again(self) -> None:
        c, fake, key, _ = await self.fake_setup()
        kwargs: dict[str, Any] = {
            "platform": "instagram",
            "text": "Hi",
            "media_urls": ["https://media.example/a.png"],
            "first_comment": None,
            "link": None,
        }
        first = await c.post(key, idempotency_key="v:1", **kwargs)
        second = await c.post(key, idempotency_key="v:1", **kwargs)
        assert (first.remote_id, first.url) == (second.remote_id, second.url)
        assert len(fake.posts) == 1
        third = await c.post(key, idempotency_key="v:2", **kwargs)
        assert third.remote_id != first.remote_id
        assert len(fake.posts) == 2

    async def test_fr_h8_3_fake_connect_url_returns_the_redirect(self) -> None:
        c, _, key, _ = await self.fake_setup()
        assert await c.connect_url(key, "https://app.example/back?x=1") == (
            "https://app.example/back?x=1"
        )

    async def test_fr_h8_3_fake_linked_is_read_live(self) -> None:
        c, fake, key, _ = await self.fake_setup()
        assert set(await c.linked_accounts(key)) == {"instagram", "facebook", "gbp", "linkedin"}
        fake.linked[key] = {"facebook": "Nori FB"}
        assert await c.linked_accounts(key) == {"facebook": "Nori FB"}
        fake.linked[key]["gbp"] = "Nori GBP"
        assert await c.linked_accounts(key) == {"facebook": "Nori FB", "gbp": "Nori GBP"}

    async def test_fr_h8_3_fake_fail_next_records_nothing(self) -> None:
        c, fake, key, _ = await self.fake_setup()
        requests_before = len(fake.requests)
        fake.fail_next.append(httpx.Response(500, text="boom"))
        with pytest.raises(agg("client").AggregatorInDoubt):
            await c.post(
                key,
                platform="facebook",
                text="Hi",
                media_urls=[],
                first_comment=None,
                link=None,
                idempotency_key="v:1",
            )
        assert len(fake.posts) == 0
        assert len(fake.requests) == requests_before
        assert fake.fail_next == []

    async def test_fr_h8_3_fake_fail_after_record_records_then_fails(self) -> None:
        c, fake, key, _ = await self.fake_setup()
        kwargs: dict[str, Any] = {
            "platform": "facebook",
            "text": "Hi",
            "media_urls": [],
            "first_comment": None,
            "link": None,
            "idempotency_key": "v:1",
        }
        fake.fail_after_record.append(httpx.ReadTimeout("dropped"))
        with pytest.raises(agg("client").AggregatorInDoubt):
            await c.post(key, **kwargs)
        assert len(fake.posts) == 1
        again = await c.post(key, **kwargs)  # the same key: the recorded post
        assert len(fake.posts) == 1
        assert again.remote_id

    async def test_fr_h8_3_fake_resolver_maps_its_host(self) -> None:
        c = agg().build_aggregator(Settings(_env_file=None))
        assert isinstance(c.fake, agg("fake").FakeAggregator)
        assert isinstance(c.fake.transport, httpx.MockTransport)
        assert await c.fake.resolver("aggregator.fake.invalid", 443) == [PUB]

    # AC 6: validate and media routing
    def publisher(self, tmp_path: Path, export: Any = None) -> tuple[Any, Any, Any]:
        settings = Settings(_env_file=None)
        c = agg().build_aggregator(settings)
        box = mod("app.core.security").SecretBox(os.urandom(32))
        store = storage_mod("local").LocalDiskStorage(tmp_path, signing_key=b"k" * 32)
        export = export or mod("app.providers.publishers.export").ExportPublisher(store)
        p = mod("app.providers.publishers.aggregator").AggregatorPublisher(c, box, store, export)
        return p, box, c

    def spec(self, box: Any, *, linked: bool = True, **changes: Any) -> Any:
        aad = mod("app.domain.social_accounts").profile_key_aad(BRAND_ID)
        values: dict[str, Any] = {
            "workspace_id": WS_ID,
            "brand_id": BRAND_ID,
            "post_id": uuid.UUID("0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5f"),
            "post_variant_id": VARIANT_ID,
            "platform": "facebook",
            "caption": "Tonkotsu ramen",
            "first_comment": None,
            "link": "https://nori.example/menu",
            "alt_text": "A bowl of ramen",
            "ai_generated": False,
            "scheduled_for": datetime(2026, 11, 20, 10, 0, tzinfo=UTC),
            "media": None,
            "aggregator_profile_key": (
                box.encrypt(f"fake-profile-{uuid.uuid4().hex}", aad) if linked else None
            ),
        }
        return mod("app.providers.publishers.base").PostSpec(**(values | changes))

    def media(self, ext: str = "png", **dims: Any) -> Any:
        key = storage_mod("keys").asset_key(WS_ID, BRAND_ID, ASSET_ID, ext)
        content_type = storage_mod("keys").CONTENT_TYPES[ext]
        return mod("app.providers.publishers.base").Media(key, content_type, ext, **dims)

    def limit(self, platform: str) -> int:
        limit: int = mod("app.services.post_generation").PLATFORM_RULES[platform].limit
        return limit

    @pytest.mark.parametrize(
        ("platform", "name"), [("facebook", "Facebook"), ("linkedin", "LinkedIn")]
    )
    async def test_fr_h8_6_validate_text_with_its_link_at_the_limit_passes(
        self, tmp_path: Path, platform: str, name: str
    ) -> None:
        p, box, _ = self.publisher(tmp_path)
        link = "https://nori.example/menu"
        room = self.limit(platform) - len(f"\n\n{link}")
        exact = self.spec(box, platform=platform, caption="c" * room, link=link, media=self.media())
        assert len(agg().post_text(platform, exact.caption, link)) == self.limit(platform)
        assert await p.validate(exact) == []
        over = self.spec(
            box, platform=platform, caption="c" * (room + 1), link=link, media=self.media()
        )
        assert await p.validate(over) == [
            f"The {name} caption is over {self.limit(platform)} characters."
        ]

    async def test_fr_h8_6_validate_instagram_needs_an_image(self, tmp_path: Path) -> None:
        p, box, _ = self.publisher(tmp_path)
        assert await p.validate(self.spec(box, platform="instagram", link=None)) == [
            "Instagram needs an image."
        ]

    async def test_fr_h8_6_validate_returns_every_message_in_order(self, tmp_path: Path) -> None:
        p, box, _ = self.publisher(tmp_path)
        limit = self.limit("instagram")
        s = self.spec(box, platform="instagram", caption="c" * (limit + 1), link=None)
        assert await p.validate(s) == [
            f"The Instagram caption is over {limit} characters.",
            "Instagram needs an image.",
        ]
        gbp = self.limit("gbp")
        s = self.spec(box, platform="gbp", caption="c" * (gbp + 1))
        assert await p.validate(s) == [
            f"The Google Business Profile caption is over {gbp} characters."
        ]

    @pytest.mark.parametrize(
        ("caption", "count"),
        [
            ("Ramen\n\n#ramen #noodles", 2),
            ("Typed #ramen, (#noodles) and #soup.\n\n#lunch", 4),
            ("#a#b#c", 3),
            ("#café #ラーメン #नमस्ते #2026 #🍜 #☕", 6),
            ("C#m, a # b, ## and #!", 0),
            ("https://nori.example/#menu https://nori.example/a?b=#c http://a.co#d", 0),
            ("https://nori.example/menu。#ramen", 1),
        ],
    )
    def test_fr_h8_hashtag_count(self, caption: str, count: int) -> None:
        assert mod("app.providers.publishers.aggregator").hashtag_count(caption) == count

    async def test_fr_h8_validate_instagram_takes_ten_hashtags(self, tmp_path: Path) -> None:
        p, box, _ = self.publisher(tmp_path)
        ten = "Lunch " + " ".join(f"#t{i}" for i in range(10))
        changes: dict[str, Any] = {"platform": "instagram", "link": None, "media": self.media()}
        # The vendor does not say whether the first comment counts, so it doesn't.
        at_limit = self.spec(box, caption=ten, first_comment="#more", **changes)
        assert await p.validate(at_limit) == []
        over = ten + "\n\n#u1 #u2"
        assert await p.validate(self.spec(box, caption=over, **changes)) == [
            "Instagram takes at most 10 hashtags, counting those typed in the caption. "
            "This post has 12; remove 2."
        ]
        assert await p.validate(self.spec(box, linked=False, caption=over, **changes)) == []
        facebook = self.spec(box, caption=over, media=self.media())
        assert await p.validate(facebook) == []

    async def test_fr_h8_6_validate_without_a_profile_key_is_the_export_result(
        self, tmp_path: Path
    ) -> None:
        export_cls = mod("app.providers.publishers.export").ExportPublisher

        class Exporting(export_cls):  # type: ignore[misc, valid-type]
            async def validate(self, spec: Any) -> list[str]:
                return ["from export"]

        store = storage_mod("local").LocalDiskStorage(tmp_path, signing_key=b"k" * 32)
        p, box, _ = self.publisher(tmp_path, export=Exporting(store))
        limit = self.limit("instagram")
        s = self.spec(box, linked=False, platform="instagram", caption="c" * (limit + 1))
        assert await p.validate(s) == ["from export"]

    def test_fr_h8_6_validate_publisher_flags(self, tmp_path: Path) -> None:
        p, _, _ = self.publisher(tmp_path)
        assert isinstance(p, mod("app.providers.publishers.base").Publisher)
        assert p.supports_idempotency is True
        assert p.publishes_ahead is False

    @pytest.mark.parametrize(
        ("platform", "ext", "dims"),
        [
            ("instagram", "webp", {"width": 1080, "height": 1350, "size_bytes": 1000}),
            ("facebook", "webp", {"width": 1080, "height": 1080, "size_bytes": 1000}),
            ("gbp", "gif", {"width": 1080, "height": 1080, "size_bytes": 1000}),
            ("instagram", "png", {"width": 1080, "height": 1920, "size_bytes": 1000}),
            ("instagram", "png", {"width": 1911, "height": 1000, "size_bytes": 1000}),
            ("instagram", "jpg", {"width": 1080, "height": 1350, "size_bytes": 8 * MiB + 1}),
            ("gbp", "png", {"width": 249, "height": 400, "size_bytes": 1000}),
            ("gbp", "png", {"width": 400, "height": 249, "size_bytes": 1000}),
            ("gbp", "jpg", {"width": 400, "height": 400, "size_bytes": 5 * MiB + 1}),
        ],
        ids=[
            "ig_webp",
            "fb_webp",
            "gbp_gif",
            "ig_9_16",
            "ig_wider_than_1_91",
            "ig_over_8_mib",
            "gbp_249_wide",
            "gbp_249_high",
            "gbp_over_5_mib",
        ],
    )
    async def test_fr_h8_6_validate_media_outside_the_rules_exports(
        self, tmp_path: Path, platform: str, ext: str, dims: dict[str, int]
    ) -> None:
        p, box, c = self.publisher(tmp_path)
        m = self.media(ext, **dims)
        store = storage_mod("local").LocalDiskStorage(tmp_path, signing_key=b"k" * 32)
        await store.put(m.key, b"image-bytes")
        s = self.spec(box, platform=platform, media=m)
        with capture_logs() as logs:
            result = await p.publish(s, f"{VARIANT_ID}:1")
        key = storage_mod("keys").export_key(WS_ID, BRAND_ID, VARIANT_ID)
        assert result.export_key == key
        assert [r for r in c.fake.requests if r.url.path == "/api/post"] == []
        events = [e for e in logs if e["event"] == "aggregator_media_export"]
        assert len(events) == 1
        assert events[0]["platform"] == platform
        assert "rule" in events[0]
        assert await p.validate(s) == []  # the export route's validate

    @pytest.mark.parametrize(
        ("platform", "ext", "dims"),
        [
            ("instagram", "jpg", {"width": 1080, "height": 1350, "size_bytes": 8 * MiB}),
            ("instagram", "png", {"width": 800, "height": 1000, "size_bytes": 1000}),
            ("instagram", "png", {"width": 1910, "height": 1000, "size_bytes": 1000}),
            ("instagram", "png", {"width": None, "height": None, "size_bytes": None}),
            ("gbp", "png", {"width": 250, "height": 250, "size_bytes": 5 * MiB}),
            ("gbp", "jpg", {"width": None, "height": None, "size_bytes": 1000}),
            ("facebook", "jpg", {"width": 4000, "height": 1000, "size_bytes": 30 * MiB}),
        ],
        ids=[
            "ig_8_mib",
            "ig_0_8",
            "ig_1_91",
            "ig_unknown_dims",
            "gbp_250_5_mib",
            "gbp_unknown_dims",
            "fb_any_size",
        ],
    )
    async def test_fr_h8_6_validate_media_at_the_limits_goes_to_the_aggregator(
        self, tmp_path: Path, platform: str, ext: str, dims: dict[str, Any]
    ) -> None:
        p, box, c = self.publisher(tmp_path)
        m = self.media(ext, **dims)
        store = storage_mod("local").LocalDiskStorage(tmp_path, signing_key=b"k" * 32)
        await store.put(m.key, b"image-bytes")
        result = await p.publish(self.spec(box, platform=platform, media=m), f"{VARIANT_ID}:1")
        assert result.export_key is None
        assert result.remote_id
        [sent] = [r for r in c.fake.requests if r.url.path == "/api/post"]
        assert json.loads(sent.content)["idempotencyKey"] == f"{VARIANT_ID}:1"

    async def test_fr_h8_6_validate_without_a_profile_key_publish_exports(
        self, tmp_path: Path
    ) -> None:
        p, box, c = self.publisher(tmp_path)
        result = await p.publish(self.spec(box, linked=False), f"{VARIANT_ID}:1")
        assert result.export_key == storage_mod("keys").export_key(WS_ID, BRAND_ID, VARIANT_ID)
        assert [r for r in c.fake.requests if r.url.path == "/api/post"] == []

    async def test_fr_h8_6_validate_unreadable_key_is_retryable_and_sends_nothing(
        self, tmp_path: Path
    ) -> None:
        p, box, c = self.publisher(tmp_path)
        aad = mod("app.domain.social_accounts").profile_key_aad(BRAND_ID)
        base = mod("app.providers.publishers.base")
        other = mod("app.core.security").SecretBox(os.urandom(32))
        for blob in (other.encrypt("fake-profile-abc", aad), box.encrypt("bad\r\nkey", aad)):
            with pytest.raises(base.PublishError) as caught:
                await p.publish(self.spec(box, aggregator_profile_key=blob), f"{VARIANT_ID}:1")
            err = caught.value
            assert (err.code, err.retryable) == ("profile_key_unreadable", True)
            assert err.message == "This brand's publishing connection can't be read."
        assert c.fake.requests == []

    async def test_fr_h8_6_validate_post_spec_repr_hides_the_profile_key(
        self, tmp_path: Path
    ) -> None:
        _, box, _ = self.publisher(tmp_path)
        s = self.spec(box)
        assert "aggregator_profile_key" not in repr(s)
        assert repr(s.aggregator_profile_key) not in repr(s)

    def test_fr_h8_6_validate_media_has_dimensions(self) -> None:
        m = self.media()
        assert (m.width, m.height, m.size_bytes) == (None, None, None)

    # AC 20: no import cycle
    @pytest.mark.parametrize(
        "module",
        [
            "app.services.publishing",
            "app.providers.publishers",
            "app.providers.publishers.aggregator",
            "app.providers.aggregator",
        ],
    )
    def test_fr_h8_20_import_cycle_fresh_imports_succeed(self, module: str) -> None:
        done = subprocess.run(  # noqa: S603
            [sys.executable, "-c", f"import {module}"],
            cwd=API_ROOT,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert done.returncode == 0, done.stderr

    def test_fr_h8_20_import_cycle_platform_names_moved(self) -> None:
        names = {
            "instagram": "Instagram",
            "facebook": "Facebook",
            "gbp": "Google Business Profile",
            "linkedin": "LinkedIn",
        }
        assert names == mod("app.domain.strategy").PLATFORM_NAMES
        from app.services.publishing import PLATFORM_NAMES

        assert names == PLATFORM_NAMES

    # Lone UTF-16 surrogates (a Node partner cutting an emoji in half) fail the UTF-8 encode of
    # the DB write, so they are partner data as invalid as a control character.
    @staticmethod
    def escaped(status: int, body: dict[str, Any]) -> httpx.Response:
        """JSON with ASCII escapes, as the partner sends it (httpx would encode raw UTF-8)."""
        return httpx.Response(
            status, content=json.dumps(body).encode(), headers={"content-type": "application/json"}
        )

    async def test_fr_h8_2_contract_linked_accounts_drops_lone_surrogates(self) -> None:
        body = {
            "activeSocialAccounts": ["instagram", "facebook"],
            "displayNames": [
                {"platform": "instagram", "username": "Caf\ud83d"},
                {"platform": "facebook", "username": "\udc00"},
            ],
        }
        got, _ = await replay("linked_accounts", self.escaped(200, body))
        assert got == {"result": {"instagram": "Caf", "facebook": None}}

    async def test_fr_h8_2_contract_post_url_with_a_lone_surrogate_is_dropped(self) -> None:
        body = copy.deepcopy(load("post_instagram")["response"]["json"])
        body["postIds"][0]["postUrl"] = "https://www.instagram.com/p/\ud800/"
        got, _ = await replay("post_instagram", self.escaped(200, body))
        assert got == {"result": {"remote_id": "test-post-ig", "url": None}}

    async def test_fr_h8_2_contract_connect_url_with_a_lone_surrogate_is_unavailable(
        self,
    ) -> None:
        body = load("connect_url")["response"]["json"] | {"url": "https://partner.example/\udfff"}
        got, _ = await replay("connect_url", self.escaped(200, body))
        assert got == {"error": {"code": "aggregator_unavailable", "retryable": True}}

    async def test_fr_h8_6_validate_a_fixed_route_is_never_rechecked(self, tmp_path: Path) -> None:
        """publishing fixes the route before the write-ahead: an in-doubt aggregator re-send goes
        to the aggregator with its key even when its media no longer fits MEDIA_RULES."""
        p, box, c = self.publisher(tmp_path)
        m = self.media("png", width=1080, height=1920, size_bytes=1000)  # 9:16 breaks Instagram
        store = storage_mod("local").LocalDiskStorage(tmp_path, signing_key=b"k" * 32)
        await store.put(m.key, b"image-bytes")
        s = self.spec(box, platform="instagram", link=None, media=m, route_fixed=True)
        assert await p.validate(s) == []
        with capture_logs() as logs:
            result = await p.publish(s, f"{VARIANT_ID}:1")
        assert (result.export_key, bool(result.remote_id)) == (None, True)
        assert len([r for r in c.fake.requests if r.url.path == "/api/post"]) == 1
        assert [e for e in logs if e["event"] == "aggregator_media_export"] == []
        exported = await p.publish(self.spec(box, linked=False, route_fixed=True, media=m), "k:1")
        assert exported.export_key is not None


def rules() -> Any:
    return mod("app.providers.publishers.aggregator")


class TestFR_E2_VideoMedia:
    """FR-E2, job 046: MEDIA_RULES lets an MP4 through the aggregator by `video_max_bytes`."""

    @staticmethod
    def video(content_type: str = "video/mp4", size: int = 1000) -> Any:
        ext = "mov" if content_type == "video/quicktime" else "mp4"
        key = storage_mod("keys").asset_key(WS_ID, BRAND_ID, ASSET_ID, ext)
        media = mod("app.providers.publishers.base").Media
        return media(key, content_type, ext, 1080, 1920, size)

    @pytest.mark.parametrize("platform", ["instagram", "facebook", "linkedin"])
    def test_fr_e2_21_an_mp4_fits_every_platform_with_video(self, platform: str) -> None:
        assert rules().broken_rule(platform, self.video()) is None

    def test_fr_e2_21_gbp_takes_no_video(self) -> None:
        assert rules().broken_rule("gbp", self.video()) == "content_type"
        assert rules().MEDIA_RULES["gbp"].video_max_bytes is None

    @pytest.mark.parametrize(
        ("platform", "mib"), [("instagram", 300), ("facebook", 1024), ("linkedin", 500)]
    )
    def test_fr_e2_21_the_video_size_limit_is_inclusive(self, platform: str, mib: int) -> None:
        assert rules().MEDIA_RULES[platform].video_max_bytes == mib * MiB
        assert rules().broken_rule(platform, self.video(size=mib * MiB)) is None
        assert rules().broken_rule(platform, self.video(size=mib * MiB + 1)) == "max_bytes"

    @pytest.mark.parametrize("platform", ["instagram", "facebook", "gbp", "linkedin"])
    def test_fr_e2_21_other_video_types_stay_content_type(self, platform: str) -> None:
        assert rules().broken_rule(platform, self.video("video/quicktime")) == "content_type"

    def test_fr_e2_21_the_image_rules_still_apply_to_images(self) -> None:
        media = mod("app.providers.publishers.base").Media
        key = storage_mod("keys").asset_key(WS_ID, BRAND_ID, ASSET_ID, "png")
        tall = media(key, "image/png", "png", 1080, 1920, 1000)
        assert rules().broken_rule("instagram", tall) == "ratio"
