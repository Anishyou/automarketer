"""The aggregator delete call (FR-H6): contract fixtures, AggregatorClient.delete, FakeAggregator's
DELETE /api/post and Publisher.delete. The build's modules are imported at call time."""

import asyncio
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

from app.core.settings import Settings
from tests.helpers import BRAND_ID, storage_mod
from tests.unit.test_aggregator import (
    FIXTURES,
    agg,
    client,
    load,
    mod,
    replay,
    walk_strings,
)

NAMES = {
    "delete_facebook",
    "delete_not_linked",
    "delete_rejected",
    "delete_server",
    "delete_rate_limited",
}
FAKE_NAMES = {"delete_facebook", "delete_not_linked"}
POST_ID = "fake-post-0123456789abcdef"


def delete_names() -> list[str]:
    return sorted(p.stem for p in FIXTURES.glob("delete_*.json"))


def error_body(code: Any, wire: str = "facebook") -> dict[str, Any]:
    return {"status": "error", "errors": [{"platform": wire, "code": code, "message": "x"}]}


def unavailable() -> dict[str, Any]:
    return {"error": {"code": "aggregator_unavailable", "retryable": True}}


class TestFR_H6_Delete:
    # AC 11: the fixtures
    def test_fr_h6_11_every_fixture_exists(self) -> None:
        assert set(delete_names()) == NAMES
        assert {n for n in NAMES if load(n)["fake"] is True} == FAKE_NAMES

    @pytest.mark.parametrize("name", sorted(NAMES))
    def test_fr_h6_11_fixtures_have_every_part(self, name: str) -> None:
        fixture = load(name)
        assert {"call", "args", "request", "response", "expect", "fake"} <= set(fixture)
        assert fixture["call"] == "delete"
        assert set(fixture["args"]) == {"profile_key", "platform", "remote_id"}
        assert fixture["request"]["method"] == "DELETE"
        assert fixture["request"]["path"] == "/api/post"
        assert fixture["request"]["json"] == {
            "id": fixture["args"]["remote_id"],
            "platforms": ["facebook"],
        }
        response = fixture["response"]
        assert isinstance(response["status"], int)
        assert "json" in response or {"body", "content_type"} <= set(response)
        assert len(fixture["expect"]) == 1
        assert set(fixture["expect"]) <= {"result", "error"}
        if "error" in fixture["expect"]:
            assert set(fixture["expect"]["error"]) == {"code", "retryable"}
        assert isinstance(fixture["fake"], bool)
        if fixture["fake"]:
            assert "json" in response

    @pytest.mark.parametrize("name", sorted(NAMES))
    def test_fr_h6_11_fixtures_hold_only_placeholder_secrets(self, name: str) -> None:
        fixture = load(name)
        headers = fixture["request"]["headers"]
        assert headers["Authorization"] == "Bearer test-api-key"
        assert headers["Profile-Key"] == "test-profile-key"
        assert fixture["args"]["profile_key"] == "test-profile-key"
        for text in walk_strings(fixture):
            assert not re.search(r"[A-Za-z0-9+/]{32,}", text), text
            assert not re.search(r"\b(sk|pk|rk)[-_][A-Za-z0-9]{6,}", text), text

    def test_fr_h6_11_fixtures_say_what_the_spec_says(self) -> None:
        assert load("delete_facebook")["response"]["status"] == 200
        assert load("delete_facebook")["response"]["json"]["status"] == "success"
        not_linked = load("delete_not_linked")
        assert not_linked["response"]["status"] == 400
        [error] = not_linked["response"]["json"]["errors"]
        assert error["code"] == 156
        assert error["message"] == "Facebook is not linked for this profile."
        rejected = load("delete_rejected")["response"]
        assert rejected["status"] == 400
        assert rejected["json"]["errors"][0]["code"] != 156
        assert load("delete_server")["response"]["status"] == 500
        assert load("delete_rate_limited")["response"]["status"] == 429
        for name in NAMES:
            assert re.fullmatch(r"fake-post-[0-9a-f]{16}", load(name)["args"]["remote_id"])

    @pytest.mark.parametrize("name", sorted(NAMES))
    async def test_fr_h6_11_client_sends_the_fixture_request(self, name: str) -> None:
        fixture = load(name)
        got, rec = await replay(name)
        assert got == fixture["expect"]
        [request] = rec.requests
        want = fixture["request"]
        assert request.method == want["method"] == "DELETE"
        assert request.url.path == want["path"]
        assert request.headers["host"] == "aggregator.example"
        assert request.headers.get("authorization") == want["headers"]["Authorization"]
        assert request.headers.get("profile-key") == want["headers"]["Profile-Key"]
        assert json.loads(request.content) == want["json"]

    async def test_fr_h6_11_client_returns_none_on_success(self) -> None:
        fixture = load("delete_facebook")
        c = client(lambda request: httpx.Response(200, json=fixture["response"]["json"]))
        assert await c.delete("test-profile-key", platform="facebook", remote_id="x") is None

    async def test_fr_h6_11_gbp_goes_out_as_gmb(self) -> None:
        got, rec = await replay("delete_facebook", platform="gbp")
        assert got == {"result": None}
        assert json.loads(rec.requests[0].content)["platforms"] == ["gmb"]

    async def test_fr_h6_11_a_timeout_is_unavailable(self) -> None:
        got, _ = await replay("delete_facebook", httpx.ReadTimeout("slow"))
        assert got == unavailable()

    async def test_fr_h6_11_a_delete_ends_inside_a_publish_jobs_retry_window(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The unpublish holds the publish lock over this call, and a publish job tries 3 times.
        backoff = mod("app.workers.queue").backoff_seconds
        assert backoff(1) + backoff(2) >= agg("client").DELETE_TIMEOUT + 5
        monkeypatch.setattr(agg("client"), "DELETE_TIMEOUT", 0.05)

        async def slow(request: httpx.Request) -> httpx.Response:
            await asyncio.sleep(5)
            return httpx.Response(200, json=load("delete_facebook")["response"]["json"])

        c = client(cast(Any, slow))
        with pytest.raises(agg("client").AggregatorError) as caught:
            await asyncio.wait_for(
                c.delete("test-profile-key", platform="facebook", remote_id="x"), 2
            )
        assert (caught.value.code, caught.value.retryable) == ("aggregator_unavailable", True)

    @pytest.mark.parametrize("status", [307, 302])
    async def test_fr_h6_11_a_redirect_is_unavailable_and_not_followed(self, status: int) -> None:
        answer = httpx.Response(status, headers={"location": "https://elsewhere.example/x"})
        got, rec = await replay("delete_facebook", answer)
        assert got == unavailable()
        assert [r.headers["host"] for r in rec.requests] == ["aggregator.example"]

    async def test_fr_h6_11_a_408_is_unavailable(self) -> None:
        got, _ = await replay("delete_facebook", httpx.Response(408))
        assert got == unavailable()

    @pytest.mark.parametrize("status", [401, 403])
    async def test_fr_h6_11_401_and_403_are_aggregator_auth(self, status: int) -> None:
        got, _ = await replay("delete_facebook", httpx.Response(status, json=error_body(156)))
        assert got == {"error": {"code": "aggregator_auth", "retryable": True}}

    @pytest.mark.parametrize("status", [500, 502])
    async def test_fr_h6_11_5xx_is_unavailable(self, status: int) -> None:
        got, _ = await replay("delete_facebook", httpx.Response(status, text="boom"))
        assert got == unavailable()

    @pytest.mark.parametrize(
        "answer",
        [
            httpx.Response(200, text="not json"),
            httpx.Response(200, json={"status": "error", "errors": []}),
            httpx.Response(200, json={"status": "pending"}),
            httpx.Response(200, json=["success"]),
        ],
        ids=["not_json", "status_error", "status_pending", "list"],
    )
    async def test_fr_h6_11_an_unconfirmed_2xx_is_unavailable(self, answer: httpx.Response) -> None:
        got, _ = await replay("delete_facebook", answer)
        assert got == unavailable()

    async def test_fr_h6_11_a_non_json_400_is_delete_rejected(self) -> None:
        got, _ = await replay("delete_facebook", httpx.Response(400, text="nope"))
        assert got == {"error": {"code": "delete_rejected", "retryable": False}}

    async def test_fr_h6_11_a_156_on_a_404_is_account_disconnected(self) -> None:
        got, _ = await replay("delete_facebook", httpx.Response(404, json=error_body(156)))
        assert got == {"error": {"code": "account_disconnected", "retryable": False}}

    async def test_fr_h6_11_a_404_without_156_is_delete_rejected(self) -> None:
        got, _ = await replay("delete_facebook", httpx.Response(404, json=error_body(404)))
        assert got == {"error": {"code": "delete_rejected", "retryable": False}}

    # FakeAggregator
    async def fake_setup(self) -> tuple[Any, Any, str, str]:
        c = agg().build_aggregator(Settings(_env_file=None))
        fake = c.fake
        assert fake is not None
        key = await c.create_profile(str(BRAND_ID))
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

    async def ask(
        self, fake: Any, key: str, bearer: str, remote_id: str, wire: str = "facebook"
    ) -> httpx.Response:
        return await self.send(
            fake,
            {
                "method": "DELETE",
                "path": "/api/post",
                "headers": {"Authorization": bearer, "Profile-Key": key},
                "json": {"id": remote_id, "platforms": [wire]},
            },
        )

    @pytest.mark.parametrize("name", sorted(FAKE_NAMES))
    async def test_fr_h6_11_fake_answers_like_the_fixture(self, name: str) -> None:
        _, fake, key, bearer = await self.fake_setup()
        fixture = load(name)
        request = json.loads(json.dumps(fixture["request"]).replace("test-profile-key", key))
        request["headers"]["Authorization"] = bearer
        if name == "delete_not_linked":
            fake.linked[key] = {"instagram": "nori"}  # the fixture's platform is Facebook
        response = await self.send(fake, request)
        assert response.status_code == fixture["response"]["status"]
        assert response.json() == fixture["response"]["json"]
        assert fake.deleted == ([POST_ID] if name == "delete_facebook" else [])

    async def test_fr_h6_11_fake_checks_run_in_order(self) -> None:
        _, fake, key, bearer = await self.fake_setup()
        assert (await self.ask(fake, key, bearer + "-x", POST_ID)).status_code == 401
        assert (await self.ask(fake, "test-profile-key", bearer, POST_ID)).json()["errors"][0][
            "code"
        ] == 156
        fake.linked[key] = {"instagram": "nori"}
        unlinked = await self.ask(fake, key, bearer, "unknown-post")  # linked before the id
        assert unlinked.json()["errors"][0]["code"] == 156
        fake.linked[key] = {"facebook": "nori"}
        for bad in ("unknown-post", POST_ID + "0", POST_ID[:-1], "fake-post-0123456789ABCDEF"):
            missing = await self.ask(fake, key, bearer, bad)
            assert missing.status_code == 404, bad
        assert fake.deleted == []
        assert (await self.ask(fake, key, bearer, POST_ID)).status_code == 200
        assert fake.deleted == [POST_ID]

    async def test_fr_h6_11_fake_names_the_wire_platform_in_the_error(self) -> None:
        _, fake, key, bearer = await self.fake_setup()
        fake.linked[key] = {"facebook": "nori"}
        response = await self.ask(fake, key, bearer, POST_ID, "gmb")
        assert response.status_code == 400
        assert response.json()["errors"][0]["platform"] == "gmb"
        assert response.json()["errors"][0]["code"] == 156

    async def test_fr_h6_11_fake_is_stateless_and_records_each_delete(self) -> None:
        c, fake, key, _ = await self.fake_setup()
        before = len(fake.requests)
        other = "fake-post-bbbbbbbbbbbbbbbb"  # never posted through this fake
        assert await c.delete(key, platform="facebook", remote_id=POST_ID) is None
        assert await c.delete(key, platform="gbp", remote_id=other) is None
        assert fake.deleted == [POST_ID, other]
        last = fake.requests[-1]
        assert len(fake.requests) == before + 2
        assert (last.method, last.url.path) == ("DELETE", "/api/post")
        assert json.loads(last.content) == {"id": other, "platforms": ["gmb"]}

    async def test_fr_h6_11_fake_fail_next_applies_to_a_delete(self) -> None:
        c, fake, key, _ = await self.fake_setup()
        fake.fail_next.append(httpx.Response(429, json=error_body(125)))
        with pytest.raises(agg("client").AggregatorError) as caught:
            await c.delete(key, platform="facebook", remote_id=POST_ID)
        assert (caught.value.code, caught.value.retryable) == ("rate_limited", True)
        assert fake.deleted == []

    # AC 12: Publisher.delete
    def aggregator_publisher(self, tmp_path: Path) -> tuple[Any, Any, Any]:
        c = agg().build_aggregator(Settings(_env_file=None))
        box = mod("app.core.security").SecretBox(os.urandom(32))
        store = storage_mod("local").LocalDiskStorage(tmp_path, signing_key=b"k" * 32)
        export = mod("app.providers.publishers.export").ExportPublisher(store)
        p = mod("app.providers.publishers.aggregator").AggregatorPublisher(c, box, store, export)
        return p, box, c

    def blob(self, box: Any, key: str, brand_id: uuid.UUID = BRAND_ID) -> bytes:
        aad = mod("app.domain.social_accounts").profile_key_aad(brand_id)
        blob: bytes = box.encrypt(key, aad)
        return blob

    async def delete(self, p: Any, blob: bytes | None, platform: str = "facebook") -> None:
        await p.delete(POST_ID, brand_id=BRAND_ID, platform=platform, aggregator_profile_key=blob)

    @pytest.mark.parametrize(
        ("platform", "message"),
        [
            ("linkedin", "We can't remove posts from LinkedIn. Delete it in the LinkedIn app."),
            (
                "gbp",
                "We can't remove posts from Google Business Profile. "
                "Delete it in the Google Business Profile app.",
            ),
        ],
    )
    async def test_fr_h6_12_export_publisher_cannot_delete(
        self, tmp_path: Path, platform: str, message: str
    ) -> None:
        store = storage_mod("local").LocalDiskStorage(tmp_path, signing_key=b"k" * 32)
        exporter = mod("app.providers.publishers.export").ExportPublisher(store)
        with pytest.raises(mod("app.providers.publishers.base").PublishError) as caught:
            await exporter.delete(
                POST_ID, brand_id=BRAND_ID, platform=platform, aggregator_profile_key=None
            )
        err = caught.value
        assert (err.code, err.retryable) == ("unpublish_unsupported", False)
        assert err.message == message

    async def test_fr_h6_12_fake_publisher_cannot_delete(self) -> None:
        fake = mod("app.providers.publishers.fake").FakePublisher()
        with pytest.raises(mod("app.providers.publishers.base").PublishError) as caught:
            await fake.delete(
                POST_ID, brand_id=BRAND_ID, platform="linkedin", aggregator_profile_key=None
            )
        assert (caught.value.code, caught.value.retryable) == ("unpublish_unsupported", False)

    async def test_fr_h6_12_publisher_success_sends_the_decrypted_key(self, tmp_path: Path) -> None:
        p, box, c = self.aggregator_publisher(tmp_path)
        key = f"fake-profile-{uuid.uuid4().hex}"
        await self.delete(p, self.blob(box, key), "gbp")
        [sent] = [r for r in c.fake.requests if r.method == "DELETE"]
        assert sent.headers["profile-key"] == key
        assert json.loads(sent.content) == {"id": POST_ID, "platforms": ["gmb"]}
        assert c.fake.deleted == [POST_ID]

    async def test_fr_h6_12_a_blob_of_another_brand_is_unreadable(self, tmp_path: Path) -> None:
        p, box, c = self.aggregator_publisher(tmp_path)
        blob = self.blob(box, f"fake-profile-{uuid.uuid4().hex}", uuid.uuid4())
        with pytest.raises(mod("app.providers.publishers.base").PublishError) as caught:
            await self.delete(p, blob)
        assert (caught.value.code, caught.value.retryable) == ("profile_key_unreadable", True)
        assert [r for r in c.fake.requests if r.method == "DELETE"] == []

    def test_fr_h6_12_delete_rejected_has_its_message(self) -> None:
        messages = mod("app.providers.publishers.aggregator").MESSAGES
        assert messages["delete_rejected"] == (
            "{name} refused to remove the post. Delete it in the {name} app."
        )

    @pytest.mark.parametrize(
        ("code", "answer", "retryable"),
        [
            ("aggregator_auth", httpx.Response(401, json=error_body(156)), True),
            ("rate_limited", httpx.Response(429, json=error_body(125)), True),
            ("aggregator_unavailable", httpx.Response(500, text="boom"), True),
            ("account_disconnected", httpx.Response(400, json=error_body(156)), False),
            ("delete_rejected", httpx.Response(400, json=error_body(137)), False),
        ],
    )
    async def test_fr_h6_12_partner_errors_map_to_publish_errors(
        self, tmp_path: Path, code: str, answer: httpx.Response, retryable: bool
    ) -> None:
        p, box, c = self.aggregator_publisher(tmp_path)
        c.fake.fail_next.append(answer)
        messages = mod("app.providers.publishers.aggregator").MESSAGES
        with pytest.raises(mod("app.providers.publishers.base").PublishError) as caught:
            await self.delete(p, self.blob(box, f"fake-profile-{uuid.uuid4().hex}"), "facebook")
        err = caught.value
        assert err.code == code
        assert err.message == messages[code].format(name="Facebook")
        assert err.retryable is retryable

    def test_fr_h6_10_unpublishable_is_all_but_instagram(self) -> None:
        unpublishable = mod("app.providers.publishers.aggregator").UNPUBLISHABLE
        assert unpublishable == {"facebook", "gbp", "linkedin"}
