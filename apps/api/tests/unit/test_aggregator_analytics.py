"""The aggregator analytics call (FR-I1): contract fixtures, AggregatorClient.post_analytics,
FakeAggregator's analytics script and AggregatorPublisher.fetch_metrics. The build's modules are
imported at call time."""

import copy
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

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
    response_of,
    shape,
    walk_strings,
)

NAMES = {
    "analytics_instagram",
    "analytics_gbp",
    "analytics_linkedin",
    "analytics_not_linked",
    "analytics_not_found",
    "analytics_rate_limited",
    "analytics_server",
    "analytics_bad_body",
}
FAKE_NAMES = {"analytics_instagram", "analytics_not_linked", "analytics_not_found"}
FIELDS = ("impressions", "reach", "likes", "comments", "shares", "saves", "clicks")
POST_ID = "fake-post-0123456789abcdef"
DEFAULT = {"impressions": 100, "reach": 80, "likes": 10, "comments": 2, "shares": 1, "saves": 1}
DEFAULT_RESULT = DEFAULT | {"clicks": 5}
BUSY = "Our publishing partner is busy."


def analytics_names() -> list[str]:
    return sorted(p.stem for p in FIXTURES.glob("analytics_*.json"))


def ig_body(**analytics: Any) -> dict[str, Any]:
    body: dict[str, Any] = copy.deepcopy(load("analytics_instagram")["response"]["json"])
    body["instagram"]["analytics"].update(analytics)
    return body


def error_body(code: Any, wire: str = "instagram") -> dict[str, Any]:
    return {"status": "error", "errors": [{"platform": wire, "code": code, "message": "x"}]}


def unavailable() -> dict[str, Any]:
    return {"error": {"code": "aggregator_unavailable", "retryable": True}}


def unlisted() -> dict[str, Any]:
    return {"error": {"code": "metrics_unavailable", "retryable": False}}


class TestFR_I1:
    # AC 1: the fixtures
    def test_fr_i1_1_contract_every_fixture_exists(self) -> None:
        assert set(analytics_names()) == NAMES
        assert {n for n in NAMES if load(n)["fake"] is True} == FAKE_NAMES

    @pytest.mark.parametrize("name", sorted(NAMES))
    def test_fr_i1_1_contract_fixtures_have_every_part(self, name: str) -> None:
        fixture = load(name)
        assert {"call", "args", "request", "response", "expect", "fake"} <= set(fixture)
        assert fixture["call"] == "post_analytics"
        assert set(fixture["args"]) == {"profile_key", "platform", "remote_id"}
        assert {"method", "path", "headers", "json"} <= set(fixture["request"])
        assert fixture["request"]["method"] == "POST"
        assert fixture["request"]["path"] == "/api/analytics/post"
        assert fixture["request"]["json"]["id"] == fixture["args"]["remote_id"]
        response = fixture["response"]
        assert isinstance(response["status"], int)
        assert "json" in response or {"body", "content_type"} <= set(response)
        assert len(fixture["expect"]) == 1
        assert set(fixture["expect"]) <= {"result", "error"}
        if "error" in fixture["expect"]:
            assert set(fixture["expect"]["error"]) == {"code", "retryable"}
        if "result" in fixture["expect"]:
            assert set(fixture["expect"]["result"]) == set(FIELDS)
        assert isinstance(fixture["fake"], bool)
        if fixture["fake"]:
            assert "json" in response

    @pytest.mark.parametrize("name", sorted(NAMES))
    def test_fr_i1_1_contract_fixtures_hold_only_placeholder_secrets(self, name: str) -> None:
        fixture = load(name)
        headers = fixture["request"]["headers"]
        assert headers["Authorization"] == "Bearer test-api-key"
        assert headers["Profile-Key"] == "test-profile-key"
        assert fixture["args"]["profile_key"] == "test-profile-key"
        for text in walk_strings(fixture):
            assert not re.search(r"[A-Za-z0-9+/]{32,}", text), text
            assert not re.search(r"\b(sk|pk|rk)[-_][A-Za-z0-9]{6,}", text), text

    def test_fr_i1_1_contract_fixtures_say_what_the_spec_says(self) -> None:
        ig = load("analytics_instagram")
        assert re.fullmatch(r"fake-post-[0-9a-f]{16}", ig["args"]["remote_id"])
        assert ig["response"]["status"] == 200
        assert set(ig["expect"]["result"]) == set(FIELDS)
        assert all(type(v) is int for v in ig["expect"]["result"].values())
        gbp = load("analytics_gbp")
        assert gbp["request"]["json"]["platforms"] == ["gmb"]
        odd = gbp["response"]["json"]["gmb"]["analytics"]
        assert (odd["likeCount"], odd["reachCount"], odd["sharesCount"]) == (True, -1, 1.5)
        assert type(odd["impressionsCount"]) is int and type(odd["clicksCount"]) is int
        assert load("analytics_not_linked")["response"]["status"] == 400
        assert load("analytics_not_linked")["response"]["json"]["errors"][0]["code"] == 156
        assert load("analytics_not_found")["args"]["remote_id"] == "unknown-post"
        assert load("analytics_not_found")["response"]["status"] == 404
        assert load("analytics_rate_limited")["response"]["status"] == 429
        assert load("analytics_server")["response"]["status"] == 503
        assert "gmb" not in load("analytics_bad_body")["response"].get("json", {})

    @pytest.mark.parametrize("name", sorted(NAMES))
    async def test_fr_i1_1_contract_client_sends_the_fixture_request(self, name: str) -> None:
        fixture = load(name)
        got, rec = await replay(name)
        assert got == fixture["expect"]
        [request] = rec.requests
        want = fixture["request"]
        assert request.method == want["method"]
        assert request.url.path == want["path"]
        assert request.headers["host"] == "aggregator.example"
        assert request.headers.get("authorization") == want["headers"]["Authorization"]
        assert request.headers.get("profile-key") == want["headers"]["Profile-Key"]
        assert json.loads(request.content) == want["json"]

    async def test_fr_i1_1_contract_a_timeout_is_unavailable(self) -> None:
        got, _ = await replay("analytics_instagram", httpx.ReadTimeout("slow"))
        assert got == unavailable()

    @pytest.mark.parametrize("status", [307, 302])
    async def test_fr_i1_1_contract_a_redirect_is_unavailable_and_not_followed(
        self, status: int
    ) -> None:
        answer = httpx.Response(status, headers={"location": "https://elsewhere.example/x"})
        got, rec = await replay("analytics_instagram", answer)
        assert got == unavailable()
        assert [r.headers["host"] for r in rec.requests] == ["aggregator.example"]

    async def test_fr_i1_1_contract_a_408_is_unavailable(self) -> None:
        got, _ = await replay("analytics_instagram", httpx.Response(408))
        assert got == unavailable()

    @pytest.mark.parametrize("status", [401, 403])
    async def test_fr_i1_1_contract_401_and_403_are_aggregator_auth(self, status: int) -> None:
        got, _ = await replay("analytics_instagram", httpx.Response(status, json=error_body(156)))
        assert got == {"error": {"code": "aggregator_auth", "retryable": True}}

    @pytest.mark.parametrize("status", [500, 502])
    async def test_fr_i1_1_contract_5xx_is_unavailable(self, status: int) -> None:
        got, _ = await replay("analytics_instagram", httpx.Response(status, text="boom"))
        assert got == unavailable()

    async def test_fr_i1_1_contract_a_non_json_400_is_metrics_unavailable(self) -> None:
        got, _ = await replay("analytics_instagram", httpx.Response(400, text="nope"))
        assert got == unlisted()

    @pytest.mark.parametrize(
        "body",
        [
            error_body(137),
            error_body(110),
            error_body("156"),
            {"status": "error", "errors": "x"},
            {"status": "error", "errors": []},
            {"status": "error", "errors": ["x"]},
            {"status": "error"},
        ],
        ids=["137", "110", "code_as_text", "errors_text", "errors_empty", "item_not_dict", "none"],
    )
    async def test_fr_i1_1_contract_other_4xx_are_metrics_unavailable(
        self, body: dict[str, Any]
    ) -> None:
        got, _ = await replay("analytics_instagram", httpx.Response(400, json=body))
        assert got == unlisted()

    async def test_fr_i1_1_contract_a_156_on_a_404_is_account_disconnected(self) -> None:
        got, _ = await replay("analytics_instagram", httpx.Response(404, json=error_body(156)))
        assert got == {"error": {"code": "account_disconnected", "retryable": False}}

    @pytest.mark.parametrize(
        "answer",
        [
            httpx.Response(200, text="not json"),
            httpx.Response(200, json={"status": "error", "errors": []}),
            httpx.Response(200, json=ig_body() | {"status": "pending"}),
            httpx.Response(200, json=["success"]),
            httpx.Response(200, json={"status": "success", "instagram": [1]}),
            httpx.Response(200, json={"status": "success", "instagram": {"analytics": [1]}}),
            httpx.Response(200, json={"status": "success", "instagram": {"id": "x"}}),
        ],
        ids=["not_json", "status_error", "status_pending", "list", "wire_list", "an_list", "no_an"],
    )
    async def test_fr_i1_1_contract_a_2xx_that_is_not_the_shape_is_unavailable(
        self, answer: httpx.Response
    ) -> None:
        got, _ = await replay("analytics_instagram", answer)
        assert got == unavailable()

    async def test_fr_i1_1_contract_a_value_over_the_int4_range_becomes_null(self) -> None:
        answer = httpx.Response(200, json=ig_body(impressionsCount=2_147_483_648))
        got, _ = await replay("analytics_instagram", answer)
        want = load("analytics_instagram")["expect"]["result"] | {"impressions": None}
        assert got == {"result": want}

    async def test_fr_i1_1_contract_the_int4_bounds_are_kept(self) -> None:
        answer = httpx.Response(200, json=ig_body(impressionsCount=2_147_483_647, reachCount=0))
        got, _ = await replay("analytics_instagram", answer)
        want = load("analytics_instagram")["expect"]["result"]
        assert got == {"result": want | {"impressions": 2_147_483_647, "reach": 0}}

    @pytest.mark.parametrize("bad", [True, False, -1, 1.0, 1.5, "7", None, [1], {"a": 1}])
    async def test_fr_i1_1_contract_only_an_int_in_range_is_kept(self, bad: Any) -> None:
        answer = httpx.Response(200, json=ig_body(likeCount=bad))
        got, _ = await replay("analytics_instagram", answer)
        want = load("analytics_instagram")["expect"]["result"]
        assert got == {"result": want | {"likes": None}}

    async def test_fr_i1_1_contract_the_wire_names_map_to_the_fields(self) -> None:
        body = ig_body(
            impressionsCount=1,
            reachCount=2,
            likeCount=3,
            commentsCount=4,
            sharesCount=5,
            savedCount=6,
            clicksCount=7,
        )
        got, _ = await replay("analytics_instagram", httpx.Response(200, json=body))
        assert got == {"result": dict(zip(FIELDS, range(1, 8), strict=True))}

    async def test_fr_i1_1_contract_the_client_returns_a_plain_dict(self) -> None:
        fixture = load("analytics_instagram")
        c = client(lambda request: response_of(fixture))
        result = await c.post_analytics("test-profile-key", platform="instagram", remote_id="x")
        assert type(result) is dict
        assert set(result) == set(FIELDS)

    # AC 2: FakeAggregator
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

    @pytest.mark.parametrize("name", sorted(FAKE_NAMES))
    async def test_fr_i1_2_fake_answers_like_the_fixture(self, name: str) -> None:
        _, fake, key, bearer = await self.fake_setup()
        fixture = load(name)
        request = json.loads(json.dumps(fixture["request"]).replace("test-profile-key", key))
        request["headers"]["Authorization"] = bearer
        if name == "analytics_not_linked":
            fake.linked[key] = {"facebook": "nori"}  # the fixture's platform is Instagram
        response = await self.send(fake, request)
        assert response.status_code == fixture["response"]["status"]
        assert shape(response.json()) == shape(fixture["response"]["json"])
        if name == "analytics_not_linked":
            assert response.json()["errors"][0]["code"] == 156
        if name == "analytics_not_found":
            assert response.json()["errors"] == [
                {"platform": "instagram", "code": 404, "message": "Post not found."}
            ]

    async def test_fr_i1_2_fake_success_body_is_exact(self) -> None:
        _, fake, key, bearer = await self.fake_setup()
        request = {
            "method": "POST",
            "path": "/api/analytics/post",
            "headers": {"Authorization": bearer, "Profile-Key": key},
            "json": {"id": POST_ID, "platforms": ["gmb"]},
        }
        response = await self.send(fake, request)
        assert response.status_code == 200
        assert response.json() == {
            "status": "success",
            "id": POST_ID,
            "gmb": {"id": POST_ID, "analytics": agg("fake").DEFAULT_ANALYTICS},
        }
        assert agg("fake").DEFAULT_ANALYTICS == {
            "impressionsCount": 100,
            "reachCount": 80,
            "likeCount": 10,
            "commentsCount": 2,
            "sharesCount": 1,
            "savedCount": 1,
            "clicksCount": 5,
        }

    async def test_fr_i1_2_fake_checks_run_in_order(self) -> None:
        _, fake, key, bearer = await self.fake_setup()

        async def ask(profile_key: str, bearer_: str, remote_id: str) -> httpx.Response:
            return await self.send(
                fake,
                {
                    "method": "POST",
                    "path": "/api/analytics/post",
                    "headers": {"Authorization": bearer_, "Profile-Key": profile_key},
                    "json": {"id": remote_id, "platforms": ["instagram"]},
                },
            )

        assert (await ask(key, bearer + "-x", POST_ID)).status_code == 401
        assert (await ask("test-profile-key", bearer, POST_ID)).json()["errors"][0]["code"] == 156
        fake.linked[key] = {"facebook": "nori"}
        unlinked = await ask(key, bearer, "unknown-post")  # linked check before the id check
        assert unlinked.json()["errors"][0]["code"] == 156
        fake.linked[key] = {"instagram": "nori"}
        for bad in ("unknown-post", POST_ID + "0", POST_ID[:-1], "xfake-post-0123456789abcdef"):
            missing = await ask(key, bearer, bad)  # fullmatch of fake-post-[0-9a-f]{16}
            assert missing.status_code == 404, bad
            assert missing.json()["errors"][0]["code"] == 404, bad
        assert (await ask(key, bearer, "fake-post-0123456789ABCDEF")).status_code == 404
        assert (await ask(key, bearer, POST_ID)).status_code == 200

    async def test_fr_i1_2_fake_a_scripted_id_returns_its_script_and_others_the_default(
        self,
    ) -> None:
        c, fake, key, _ = await self.fake_setup()
        scripted, other = "fake-post-aaaaaaaaaaaaaaaa", "fake-post-bbbbbbbbbbbbbbbb"
        fake.analytics[scripted] = {"impressionsCount": 7, "reachCount": 3, "likeCount": 0}
        got = await c.post_analytics(key, platform="instagram", remote_id=scripted)
        assert got == {f: None for f in FIELDS} | {"impressions": 7, "reach": 3, "likes": 0}
        assert await c.post_analytics(key, platform="instagram", remote_id=other) == DEFAULT_RESULT
        second = agg().build_aggregator(Settings(_env_file=None))
        key2 = await second.create_profile(str(BRAND_ID))
        got = await second.post_analytics(key2, platform="instagram", remote_id=scripted)
        assert got == DEFAULT_RESULT  # a fresh fake has no script

    async def test_fr_i1_2_fake_every_request_is_recorded(self) -> None:
        c, fake, key, _ = await self.fake_setup()
        before = len(fake.requests)
        await c.post_analytics(key, platform="gbp", remote_id=POST_ID)
        assert len(fake.requests) == before + 1
        last = fake.requests[-1]
        assert (last.method, last.url.path) == ("POST", "/api/analytics/post")
        assert json.loads(last.content) == {"id": POST_ID, "platforms": ["gmb"]}

    async def test_fr_i1_2_fake_fail_next_applies_to_this_call(self) -> None:
        c, fake, key, _ = await self.fake_setup()
        before = len(fake.requests)
        fake.fail_next.append(httpx.Response(429, json=error_body(125)))
        with pytest.raises(agg("client").AggregatorError) as caught:
            await c.post_analytics(key, platform="instagram", remote_id=POST_ID)
        assert (caught.value.code, caught.value.retryable) == ("rate_limited", True)
        assert len(fake.requests) == before  # fail_next records nothing
        assert fake.fail_next == []
        assert await c.post_analytics(key, platform="instagram", remote_id=POST_ID)

    async def test_fr_i1_2_fake_fail_after_record_records_then_fails(self) -> None:
        c, fake, key, _ = await self.fake_setup()
        before = len(fake.requests)
        fake.fail_after_record.append(httpx.Response(503, text="lost"))
        with pytest.raises(agg("client").AggregatorError) as caught:
            await c.post_analytics(key, platform="instagram", remote_id=POST_ID)
        assert (caught.value.code, caught.value.retryable) == ("aggregator_unavailable", True)
        assert len(fake.requests) == before + 1
        assert fake.fail_after_record == []

    # AC 3: AggregatorPublisher.fetch_metrics
    def publisher(self, tmp_path: Path) -> tuple[Any, Any, Any]:
        c = agg().build_aggregator(Settings(_env_file=None))
        box = mod("app.core.security").SecretBox(os.urandom(32))
        store = storage_mod("local").LocalDiskStorage(tmp_path, signing_key=b"k" * 32)
        export = mod("app.providers.publishers.export").ExportPublisher(store)
        p = mod("app.providers.publishers.aggregator").AggregatorPublisher(c, box, store, export)
        return p, box, c

    def blob(self, box: Any, key: str) -> bytes:
        aad = mod("app.domain.social_accounts").profile_key_aad(BRAND_ID)
        blob: bytes = box.encrypt(key, aad)
        return blob

    async def fetch(
        self, p: Any, blob: bytes | None, platform: str = "instagram", remote_id: str = POST_ID
    ) -> Any:
        return await p.fetch_metrics(
            remote_id, brand_id=BRAND_ID, platform=platform, aggregator_profile_key=blob
        )

    async def test_fr_i1_3_publisher_success_returns_the_metrics_with_the_decrypted_key(
        self, tmp_path: Path
    ) -> None:
        p, box, c = self.publisher(tmp_path)
        key = f"fake-profile-{uuid.uuid4().hex}"
        got = await self.fetch(p, self.blob(box, key), "gbp")
        assert got == mod("app.providers.publishers.base").PostMetrics(100, 80, 10, 2, 1, 1, 5)
        [sent] = [r for r in c.fake.requests if r.url.path == "/api/analytics/post"]
        assert sent.headers["profile-key"] == key
        assert json.loads(sent.content) == {"id": POST_ID, "platforms": ["gmb"]}

    async def test_fr_i1_3_publisher_empty_metrics_return_none(self, tmp_path: Path) -> None:
        p, box, c = self.publisher(tmp_path)
        c.fake.analytics[POST_ID] = {}
        assert await self.fetch(p, self.blob(box, f"fake-profile-{uuid.uuid4().hex}")) is None

    async def test_fr_i1_3_publisher_all_odd_values_return_none(self, tmp_path: Path) -> None:
        p, box, c = self.publisher(tmp_path)
        c.fake.analytics[POST_ID] = {"impressionsCount": -1, "reachCount": True}
        assert await self.fetch(p, self.blob(box, f"fake-profile-{uuid.uuid4().hex}")) is None

    async def test_fr_i1_3_publisher_partial_metrics_keep_the_nulls(self, tmp_path: Path) -> None:
        p, box, c = self.publisher(tmp_path)
        c.fake.analytics[POST_ID] = {"reachCount": 200, "likeCount": 10}
        got = await self.fetch(p, self.blob(box, f"fake-profile-{uuid.uuid4().hex}"))
        assert got == mod("app.providers.publishers.base").PostMetrics(
            None, 200, 10, None, None, None, None
        )

    async def test_fr_i1_3_publisher_without_a_key_returns_none_and_sends_nothing(
        self, tmp_path: Path
    ) -> None:
        p, _, c = self.publisher(tmp_path)
        assert await self.fetch(p, None) is None
        assert c.fake.requests == []

    async def test_fr_i1_3_publisher_a_blob_of_another_key_is_unreadable(
        self, tmp_path: Path
    ) -> None:
        p, _, c = self.publisher(tmp_path)
        other = mod("app.core.security").SecretBox(os.urandom(32))
        blob = self.blob(other, f"fake-profile-{uuid.uuid4().hex}")
        with pytest.raises(mod("app.providers.publishers.base").PublishError) as caught:
            await self.fetch(p, blob)
        err = caught.value
        assert (err.code, err.retryable) == ("profile_key_unreadable", True)
        assert err.message == "This brand's publishing connection can't be read."
        assert c.fake.requests == []

    async def test_fr_i1_3_publisher_rate_limit_is_retryable(self, tmp_path: Path) -> None:
        p, box, c = self.publisher(tmp_path)
        c.fake.fail_next.append(httpx.Response(429, json=error_body(125)))
        with pytest.raises(mod("app.providers.publishers.base").PublishError) as caught:
            await self.fetch(p, self.blob(box, f"fake-profile-{uuid.uuid4().hex}"))
        err = caught.value
        assert (err.code, err.message, err.retryable) == ("rate_limited", BUSY, True)

    async def test_fr_i1_3_publisher_a_156_is_account_disconnected(self, tmp_path: Path) -> None:
        p, box, c = self.publisher(tmp_path)
        key = f"fake-profile-{uuid.uuid4().hex}"
        c.fake.linked[key] = {"facebook": "nori"}
        with pytest.raises(mod("app.providers.publishers.base").PublishError) as caught:
            await self.fetch(p, self.blob(box, key))
        err = caught.value
        assert (err.code, err.retryable) == ("account_disconnected", False)
        assert (
            err.message
            == "Instagram is no longer connected. Reconnect it in Settings, Social accounts."
        )

    async def test_fr_i1_3_publisher_an_unknown_post_is_metrics_unavailable(
        self, tmp_path: Path
    ) -> None:
        p, box, _ = self.publisher(tmp_path)
        with pytest.raises(mod("app.providers.publishers.base").PublishError) as caught:
            await self.fetch(p, self.blob(box, f"fake-profile-{uuid.uuid4().hex}"), "gbp", "nope")
        err = caught.value
        assert (err.code, err.retryable) == ("metrics_unavailable", False)
        assert err.message == "Google Business Profile has no results for this post."
