"""Publishing through the aggregator (FR-H8, NFR-C1, NFR-S6): the tick, the publish job and
AggregatorPublisher over the FakeAggregator. The publishing rig is imported by name from
test_publishing (never its Test* classes), so its autouse `isolate` applies here too."""

import importlib
import io
import json
import os
import socket
import uuid
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
import structlog
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import Settings
from tests.api.test_storage_route import request_target
from tests.conftest import Committed
from tests.helpers import job_row, park_notices, sql
from tests.integration import test_publishing, test_social_accounts
from tests.integration.test_publishing import (
    IN_DOUBT_IG,
    PAST,
    Api,
    Rig,
    attempts_of,
    claimed,
    counts,
    export_publisher,
    make_due,
    post_row,
    requeue_now,
    set_variant,
    sha,
    short_links,
)
from tests.integration.test_social_accounts import Api as SocialApi
from tests.integration.test_social_accounts import new_brand, plaintext_key

# The fixtures by name: pytest collects them from this module (the autouse isolate included).
isolate = test_publishing.isolate
storage = test_publishing.storage
rig = test_publishing.rig
api = test_publishing.api
social_app = test_social_accounts.social_app

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "aggregator"
WIRE = {"instagram": "instagram", "facebook": "facebook", "gbp": "gmb", "linkedin": "linkedin"}
ASPECT = {"instagram": "4:5", "facebook": "1:1", "gbp": "1:1", "linkedin": "1:1"}
UNREADABLE = "This brand's publishing connection can't be read."
PERMANENT = {
    "error_not_linked": (
        "account_disconnected",
        "Instagram is no longer connected. Reconnect it in Settings, Social accounts.",
    ),
    "error_media": ("media_rejected", "Instagram refused the image. Replace it and try again."),
    "error_text": ("text_rejected", "Instagram refused the caption. Edit it and try again."),
    "error_unknown_code": ("platform_rejected", "Instagram refused the post."),
}
RETRYABLE = {
    "error_rate_limited": ("rate_limited", "Our publishing partner is busy."),
    "error_unauthorized": ("aggregator_auth", "Our publishing partner refused our credentials."),
    "dns": ("aggregator_unavailable", "Our publishing partner could not be reached."),
}


def mod(name: str) -> Any:
    return importlib.import_module(name)


def aad(brand_id: uuid.UUID) -> bytes:
    value: bytes = mod("app.domain.social_accounts").profile_key_aad(brand_id)
    return value


def fixture_response(name: str) -> httpx.Response:
    r = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))["response"]
    if "json" in r:
        return httpx.Response(r["status"], json=r["json"])
    return httpx.Response(r["status"], text=r["body"], headers={"content-type": r["content_type"]})


def retry_delay() -> timedelta:
    return timedelta(seconds=mod("app.services.publishing").RETRY_DELAYS[0])


class Agg:
    """One AggregatorPublisher on every platform of the rig: the fake-mode
    client (or `client`), the fake-mode SecretBox and the rig's storage."""

    def __init__(self, r: Rig, *, client: Any = None, export: Any = None) -> None:
        settings = Settings(_env_file=None)
        self.client = client or mod("app.providers.aggregator").build_aggregator(settings)
        self.fake = self.client.fake
        self.box = mod("app.core.security").secret_box(settings)
        self.export = export or export_publisher(r.storage)
        self.r = r
        self.publisher = mod("app.providers.publishers.aggregator").AggregatorPublisher(
            self.client, self.box, r.storage, self.export
        )
        r.route(**dict.fromkeys(WIRE, self.publisher))

    def sent(self) -> list[httpx.Request]:
        return [q for q in self.fake.requests if q.url.path == "/api/post"]

    def sent_keys(self) -> list[str]:
        return [json.loads(q.content)["idempotencyKey"] for q in self.sent()]

    async def link(
        self,
        brand_id: uuid.UUID,
        platforms: tuple[str, ...] = ("instagram", "facebook", "gbp"),
        *,
        box: Any = None,
    ) -> str:
        """Stores the brand's encrypted profile key and a current account per platform."""
        key = f"fake-profile-{uuid.uuid4().hex}"
        blob = (box or self.box).encrypt(key, aad(brand_id))
        engine, ws = self.r.engine, self.r.c.workspace_id
        await sql(
            engine,
            "INSERT INTO aggregator_profiles (id, workspace_id, brand_id, profile_key) "
            "VALUES (gen_random_uuid(), :w, :b, :k)",
            w=ws,
            b=brand_id,
            k=blob,
        )
        for platform in platforms:
            await sql(
                engine,
                "INSERT INTO social_accounts "
                "(id, workspace_id, brand_id, platform, handle, consented_at) "
                "VALUES (gen_random_uuid(), :w, :b, :p, 'nori', now())",
                w=ws,
                b=brand_id,
                p=platform,
            )
        return key


async def resend(fake: Any, request: httpx.Request) -> dict[str, Any]:
    """The fake's answer to the same request again (same idempotencyKey: the first response)."""
    async with httpx.AsyncClient(transport=fake.transport) as http:
        again = httpx.Request(
            request.method, request.url, headers=request.headers, content=request.content
        )
        response = await http.send(again)
    body: dict[str, Any] = response.json()
    return body


def no_dns_client() -> Any:
    async def nowhere(host: str, port: int) -> list[str]:
        raise socket.gaierror(host)

    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError("nothing is sent when DNS fails")

    return mod("app.providers.aggregator.client").AggregatorClient(
        "https://aggregator.fake.invalid",
        "test-api-key",
        domain="automarketer",
        private_key="test-private-key",
        resolver=nowhere,
        transport=httpx.MockTransport(refuse),
    )


class CrashingExport:
    """An ExportPublisher that crashes once after writing the ZIP: an export left in doubt."""

    supports_idempotency = True
    publishes_ahead = True

    def __init__(self, storage: Any) -> None:
        self.inner = export_publisher(storage)
        self.calls: list[str] = []

    async def validate(self, spec: Any) -> list[str]:
        issues: list[str] = await self.inner.validate(spec)
        return issues

    async def publish(self, spec: Any, idempotency_key: str) -> Any:
        self.calls.append(idempotency_key)
        result = await self.inner.publish(spec, idempotency_key)
        if len(self.calls) == 1:
            raise RuntimeError("crashed after the write")
        return result

    async def fetch_metrics(
        self, remote_id: str, *, brand_id: uuid.UUID, platform: str, aggregator_profile_key: Any
    ) -> None:
        return None


@pytest.fixture
def json_logging() -> Iterator[None]:
    mod("app.core.logging").configure_logging("INFO")
    yield
    structlog.reset_defaults()


class TestFR_H8:
    # AC 7: success
    async def test_fr_h8_7_success_publishes_every_platform_through_the_aggregator(
        self, committed: Committed, api: tuple[Api, Any]
    ) -> None:
        client, store = api
        r = Rig(committed, store)
        a = Agg(r)
        s, job_id = await claimed(r, platforms=tuple(WIRE))
        key = await a.link(s.brand_id, tuple(WIRE))
        await sql(
            r.engine,
            "UPDATE post_variants SET first_comment = 'Recipe in the comments' WHERE id = :i",
            i=s.variants["instagram"],
        )
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "published"
        assert (await job_row(r.engine, job_id))["result"]["outcome"] == "published"
        attempts = {x["platform"]: x for x in await attempts_of(r.engine, s.post_id)}
        sent = {json.loads(q.content)["platforms"][0]: q for q in a.sent()}
        assert len(a.sent()) == 4
        assert set(sent) == set(WIRE.values())
        keys = mod("app.providers.storage.keys")
        for platform, wire in WIRE.items():
            attempt, request = attempts[platform], sent[wire]
            body = json.loads(request.content)
            assert attempt["status"] == "succeeded"
            assert attempt["via_aggregator"] is True
            assert attempt["export_key"] is None
            assert body["idempotencyKey"] == attempt["idempotency_key"]
            assert attempt["idempotency_key"] == f"{s.variants[platform]}:1"
            assert request.headers["profile-key"] == key
            assert body["platforms"] == [wire]
            [media_url] = body["mediaUrls"]
            rendition = s.renditions[ASPECT[platform]]
            want = keys.asset_key(committed.workspace_id, s.brand_id, rendition, "png")
            assert urlsplit(media_url).path == f"/v1/storage/{want}"
            got = await client.client.get(request_target(media_url))
            assert got.status_code == 200
            assert got.content == b"png-" + str(rendition).encode()
            answer = await resend(a.fake, request)
            assert attempt["remote_id"] == answer["id"]
            [entry] = [e for e in answer["postIds"] if e["platform"] == wire]
            assert attempt["url"] == entry["postUrl"]
        fb, li, gmb, ig = (
            json.loads(sent[w].content) for w in ("facebook", "linkedin", "gmb", "instagram")
        )
        short = {}  # the links go out as short links (FR-I7)
        for platform in ("facebook", "gbp", "linkedin"):
            rows = await short_links(r.engine, s.variants[platform])
            short[platform] = {x["url_hash"]: x["short_url"] for x in rows}[sha(s.links[platform])]
        for body, platform in ((fb, "facebook"), (li, "linkedin")):
            assert body["post"] == f"{s.captions[platform]}\n\n{short[platform]}"
        assert gmb["post"] == s.captions["gbp"]
        assert gmb["gmbOptions"] == {
            "callToAction": {"actionType": "learn_more", "url": short["gbp"]}
        }
        assert ig["firstComment"] == {"comment": "Recipe in the comments"}
        assert ig["post"] == s.captions["instagram"]

    # AC 9: error mapping on a fresh attempt
    @pytest.mark.parametrize("name", sorted(PERMANENT))
    async def test_fr_h8_9_mapping_permanent_errors_fail_the_post(
        self, committed: Committed, storage: Any, name: str
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, job_id = await claimed(r)
        await a.link(s.brand_id)
        a.fake.fail_next.append(fixture_response(name))
        await r.run_once()
        code, message = PERMANENT[name]
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["error_code"]) == ("failed", code)
        assert attempt["error_message"] == message
        assert attempt["via_aggregator"] is True
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == ("failed", message)
        assert (await job_row(r.engine, job_id))["result"]["outcome"] == "failed"

    @pytest.mark.parametrize("name", sorted(RETRYABLE))
    async def test_fr_h8_9_mapping_retryable_errors_retry_with_a_new_key(
        self, committed: Committed, storage: Any, name: str
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r, client=no_dns_client() if name == "dns" else None)
        s, _ = await claimed(r)
        await a.link(s.brand_id)
        if name != "dns":
            a.fake.fail_next.append(fixture_response(name))
        await r.run_once()
        code, message = RETRYABLE[name]
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["error_code"]) == ("failed", code)
        assert attempt["error_message"] == message
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["publish_job_id"]) == ("scheduled", None)
        assert post["publish_at"] - attempt["finished_at"] == retry_delay()
        await make_due(r.engine, s.post_id)
        assert (await r.tick())["claimed"] == 1
        await r.run_once()
        first, second = await attempts_of(r.engine, s.post_id)
        variant = s.variants["instagram"]
        assert (second["attempt_no"], second["idempotency_key"]) == (2, f"{variant}:2")
        if name != "dns":
            assert second["status"] == "succeeded"
            assert a.sent_keys() == [f"{variant}:2"]  # fail_next recorded nothing
            assert (await post_row(r.engine, s.post_id))["status"] == "published"

    # AC 10: in doubt, then the same key
    @pytest.mark.parametrize(
        "failure",
        [
            httpx.Response(500, text="Internal Server Error"),
            httpx.ReadTimeout("dropped"),
            httpx.Response(200, json={"status": "success", "postIds": []}),
        ],
        ids=["500", "timeout", "200_without_id"],
    )
    async def test_fr_h8_10_in_doubt_resends_the_same_key(
        self, committed: Committed, storage: Any, failure: httpx.Response | Exception
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, job_id = await claimed(r)
        await a.link(s.brand_id)
        a.fake.fail_after_record.append(failure)
        await r.run_once()
        assert len(a.fake.posts) == 1
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["via_aggregator"]) == ("publishing", True)
        job = await job_row(r.engine, job_id)
        assert job["status"] == "queued"
        assert job["error"]["code"] == "aggregator_in_doubt"
        await requeue_now(r.engine, job_id)
        await r.run_once()
        key = f"{s.variants['instagram']}:1"
        assert a.sent_keys() == [key, key]
        assert len(a.fake.posts) == 1
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert attempt["status"] == "succeeded"
        assert attempt["remote_id"] == (await resend(a.fake, a.sent()[0]))["id"]
        assert (await post_row(r.engine, s.post_id))["status"] == "published"

    async def test_fr_h8_too_many_hashtags_refuse_a_new_attempt_but_not_a_resend(
        self, committed: Committed, storage: Any
    ) -> None:
        over = "UPDATE post_variants SET text = :t WHERE id = :i"
        tags = " ".join(f"#t{i}" for i in range(11))
        r = Rig(committed, storage)
        a = Agg(r)
        s, _ = await claimed(r)
        await a.link(s.brand_id)
        await sql(r.engine, over, t=tags, i=s.variants["instagram"])
        await r.run_once()
        assert a.sent() == []
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["error_code"]) == ("failed", "validation_failed")
        post = await post_row(r.engine, s.post_id)
        assert post["status"] == "failed"
        assert post["failure_reason"].startswith("Instagram takes at most 10 hashtags")

        # Sent before this rule existed and in doubt: re-sent with its key, never newly refused.
        s, job_id = await claimed(r)
        await a.link(s.brand_id)
        a.fake.fail_after_record.append(httpx.Response(502, text="Bad Gateway"))
        await park_notices(r.engine)
        await r.run_once()
        await sql(r.engine, over, t=tags, i=s.variants["instagram"])
        await requeue_now(r.engine, job_id)
        await r.run_once()
        key = f"{s.variants['instagram']}:1"
        assert a.sent_keys() == [key, key]
        assert (await post_row(r.engine, s.post_id))["status"] == "published"

    async def test_fr_h8_10_in_doubt_then_refused_ends_unknown(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, job_id = await claimed(r)
        await a.link(s.brand_id)
        a.fake.fail_after_record.append(httpx.Response(502, text="Bad Gateway"))
        await r.run_once()
        a.fake.fail_next.append(fixture_response("error_not_linked"))
        await requeue_now(r.engine, job_id)
        await r.run_once()
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["error_code"]) == ("unknown", "outcome_unknown")
        assert attempt["error_message"] == IN_DOUBT_IG
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == ("failed", IN_DOUBT_IG)
        assert len(a.fake.posts) == 1

    # AC 19: an unreadable key on publish
    async def test_fr_h8_19_unreadable_key_retries_without_sending(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, _ = await claimed(r)
        other = mod("app.core.security").SecretBox(os.urandom(32))
        await a.link(s.brand_id, box=other)
        await r.run_once()
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["error_code"]) == ("failed", "profile_key_unreadable")
        assert attempt["error_message"] == UNREADABLE
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["publish_job_id"]) == ("scheduled", None)
        assert post["publish_at"] - attempt["finished_at"] == retry_delay()
        assert a.fake.requests == []


class TestNFR_C1:
    # AC 8: an unconnected platform exports
    async def test_nfr_c1_8_unconnected_platform_exports(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, _ = await claimed(r, platforms=("instagram", "facebook"))
        await a.link(s.brand_id, ("instagram",))
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "exported"
        attempts = {x["platform"]: x for x in await attempts_of(r.engine, s.post_id)}
        export_key = mod("app.providers.storage.keys").export_key(
            committed.workspace_id, s.brand_id, s.variants["facebook"]
        )
        fb, ig = attempts["facebook"], attempts["instagram"]
        assert (fb["status"], fb["export_key"], fb["via_aggregator"]) == (
            "succeeded",
            export_key,
            False,
        )
        assert await storage.get(export_key)
        assert (ig["status"], ig["via_aggregator"], ig["export_key"]) == ("succeeded", True, None)
        assert [json.loads(q.content)["platforms"] for q in a.sent()] == [["instagram"]]

    async def test_nfr_c1_8_unconnected_brand_without_a_profile_exports(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, _ = await claimed(r, platforms=("gbp",))
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "exported"
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert attempt["export_key"] is not None
        assert attempt["via_aggregator"] is False
        assert a.fake.requests == []

    async def test_nfr_c1_8_unconnected_after_disconnect_exports(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, _ = await claimed(r, platforms=("facebook",))
        await a.link(s.brand_id, ("facebook",))
        await sql(
            r.engine,
            "UPDATE social_accounts SET disconnected_at = now() WHERE brand_id = :b",
            b=s.brand_id,
        )
        await r.run_once()
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["via_aggregator"], attempt["status"]) == (False, "succeeded")
        assert attempt["export_key"] is not None
        assert a.sent() == []

    # AC 11: the route recorded at write-ahead survives a sync
    async def test_nfr_c1_11_attempt_route_export_stays_export(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        export = CrashingExport(storage)
        a = Agg(r, export=export)
        s, job_id = await claimed(r, platforms=("facebook",))
        await a.link(s.brand_id, ())  # a profile, but Facebook is not connected
        await r.run_once()
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["via_aggregator"]) == ("publishing", False)
        await sql(
            r.engine,
            "INSERT INTO social_accounts "
            "(id, workspace_id, brand_id, platform, handle, consented_at, created_at) "
            "VALUES (gen_random_uuid(), :w, :b, 'facebook', 'nori', :t, :t)",
            w=committed.workspace_id,
            b=s.brand_id,
            t=attempt["created_at"] - timedelta(minutes=1),
        )
        await requeue_now(r.engine, job_id)
        await r.run_once()
        key = f"{s.variants['facebook']}:1"
        assert export.calls == [key, key]
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert attempt["status"] == "succeeded"
        assert attempt["export_key"] is not None
        assert attempt["via_aggregator"] is False
        assert a.sent() == []
        assert (await post_row(r.engine, s.post_id))["status"] == "exported"

    async def test_nfr_c1_11_attempt_route_aggregator_stays_aggregator(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, job_id = await claimed(r)
        await a.link(s.brand_id, ("instagram",))
        a.fake.fail_after_record.append(httpx.Response(500, text="Internal Server Error"))
        await r.run_once()
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["via_aggregator"]) == ("publishing", True)
        await sql(
            r.engine,
            "UPDATE social_accounts SET disconnected_at = :t WHERE brand_id = :b",
            b=s.brand_id,
            t=attempt["created_at"] - timedelta(minutes=1),
        )
        await requeue_now(r.engine, job_id)
        await r.run_once()
        key = f"{s.variants['instagram']}:1"
        assert a.sent_keys() == [key, key]
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["export_key"]) == ("succeeded", None)
        export_key = mod("app.providers.storage.keys").export_key(
            committed.workspace_id, s.brand_id, s.variants["instagram"]
        )
        with pytest.raises(mod("app.providers.storage.base").ObjectNotFound):
            await storage.get(export_key)
        assert (await post_row(r.engine, s.post_id))["status"] == "published"

    # The MEDIA_RULES half of the route is decided once, before the write-ahead, too: deleting
    # the rendition between an in-doubt attempt and its re-send never changes the route.
    async def test_nfr_c1_11_attempt_route_aggregator_stays_after_the_rendition_goes(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, job_id = await claimed(r)
        await a.link(s.brand_id, ("instagram",))
        await set_dims(r, s.asset_id, 1080, 1920)  # the 9:16 original breaks Instagram's ratio
        a.fake.fail_after_record.append(httpx.Response(500, text="Internal Server Error"))
        await r.run_once()
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["via_aggregator"]) == ("publishing", True)
        await delete_asset(r, s.renditions["4:5"])
        await requeue_now(r.engine, job_id)
        await r.run_once()
        key = f"{s.variants['instagram']}:1"
        assert a.sent_keys() == [key, key]
        original = mod("app.providers.storage.keys").asset_key(
            committed.workspace_id, s.brand_id, s.asset_id, "png"
        )
        resent = json.loads(a.sent()[1].content)["mediaUrls"][0]
        assert urlsplit(resent).path == f"/v1/storage/{original}"
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["export_key"]) == ("succeeded", None)
        assert (await post_row(r.engine, s.post_id))["status"] == "published"

    async def test_nfr_c1_11_attempt_route_media_export_stays_after_the_rendition_goes(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        export = CrashingExport(storage)
        a = Agg(r, export=export)
        s, job_id = await claimed(r)
        await a.link(s.brand_id, ("instagram",))
        await set_dims(r, s.renditions["4:5"], 1080, 1920)  # the rendition breaks the ratio
        await r.run_once()
        [attempt] = await attempts_of(r.engine, s.post_id)
        # Recorded as the route taken: exported for its media, although Instagram is connected.
        assert (attempt["status"], attempt["via_aggregator"]) == ("publishing", False)
        await delete_asset(r, s.renditions["4:5"])  # the original fits the rules
        await requeue_now(r.engine, job_id)
        await r.run_once()
        key = f"{s.variants['instagram']}:1"
        assert export.calls == [key, key]
        assert a.sent() == []
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["via_aggregator"]) == ("succeeded", False)
        assert attempt["export_key"] is not None
        assert (await post_row(r.engine, s.post_id))["status"] == "exported"


async def set_dims(r: Rig, asset_id: Any, width: int, height: int) -> None:
    await sql(
        r.engine,
        "UPDATE assets SET width = :w, height = :h WHERE id = :i",
        w=width,
        h=height,
        i=asset_id,
    )


async def delete_asset(r: Rig, asset_id: Any) -> None:
    await sql(r.engine, "UPDATE assets SET deleted_at = now() WHERE id = :i", i=asset_id)


def leaks(haystacks: list[str], secrets: list[str | None]) -> list[str]:
    return [s for s in secrets if s and any(s in h for h in haystacks)]


class TestNFR_S6:
    # AC 17: no secrets out
    @pytest.mark.parametrize("case", ["server_echoes_the_key", "rejection_echoes_the_caption"])
    async def test_nfr_s6_17_secrets_stay_out_of_logs_jobs_and_attempts(
        self,
        committed: Committed,
        storage: Any,
        json_logging: None,
        capsys: pytest.CaptureFixture[str],
        case: str,
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, job_id = await claimed(r)
        key = await a.link(s.brand_id)
        await a.client.connect_url(key, "https://app.example/back")  # records the private key
        caption = s.captions["instagram"]
        if case == "server_echoes_the_key":
            failure = httpx.Response(500, text=f"upstream failed for profile {key}")
        else:
            body = {
                "status": "error",
                "errors": [{"platform": "instagram", "code": 999, "message": f"{caption} {key}"}],
            }
            failure = httpx.Response(400, json=body)
        a.fake.fail_after_record.append(failure)
        await r.run_once()
        out = capsys.readouterr().out
        assert '"event"' in out  # the JSON logs were captured
        [sent] = a.sent()
        [jwt] = [q for q in a.fake.requests if q.url.path == "/api/profiles/generateJWT"]
        api_key = sent.headers.get("authorization", "").removeprefix("Bearer ")
        private_key = json.loads(jwt.content)["privateKey"]
        media_url = json.loads(sent.content)["mediaUrls"][0]
        assert sent.headers["profile-key"] == key
        job = await job_row(r.engine, job_id)
        post = await post_row(r.engine, s.post_id)
        attempts = await attempts_of(r.engine, s.post_id)
        stored = [
            repr(job["error"]),
            repr(job["result"]),
            repr(post["failure_reason"]),
            *(repr((x["error_code"], x["error_message"])) for x in attempts),
        ]
        assert leaks([out, *stored], [key, api_key, private_key, media_url]) == []
        assert leaks(stored, [caption, s.texts["instagram"]]) == []
        if case == "rejection_echoes_the_caption":
            assert post["failure_reason"] == "Instagram refused the post."
        else:
            assert job["error"]["code"] == "aggregator_in_doubt"

    async def test_nfr_s6_17_secrets_stay_out_of_connect_logs_and_envelopes(
        self,
        committed: Committed,
        social_app: tuple[FastAPI, httpx.AsyncClient],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        app, client = social_app  # make_app configured JSON logging on stdout
        brand_id = await new_brand(committed.engine, committed.workspace_id)
        api_ = SocialApi(client, brand_id)
        editor = await committed.sign_in("editor")
        connected = await api_.connect(editor)
        assert connected.status_code == 200, connected.text
        connect_url = connected.json()["url"]
        key = await plaintext_key(app, committed.engine, brand_id)
        fake = app.state.aggregator.fake
        fake.fail_next.append(httpx.Response(500, text=f"echo {key}"))
        failed = await api_.sync(editor)
        assert failed.status_code == 502
        fake.fail_next.append(httpx.Response(500, text=f"echo {key}"))
        failed_connect = await api_.connect(editor)
        assert failed_connect.status_code == 502
        out = capsys.readouterr().out
        assert '"event"' in out
        [jwt] = [q for q in fake.requests if q.url.path == "/api/profiles/generateJWT"]
        api_key = jwt.headers.get("authorization", "").removeprefix("Bearer ")
        private_key = json.loads(jwt.content)["privateKey"]
        envelopes = [failed.text, failed_connect.text]
        assert leaks([out, *envelopes], [key, api_key, private_key, connect_url]) == []
        assert leaks([connected.text], [key, api_key, private_key]) == []

    async def test_nfr_s6_17_secrets_post_spec_repr_hides_the_key(self) -> None:
        box = mod("app.core.security").SecretBox(os.urandom(32))
        brand_id = uuid.uuid4()
        blob = box.encrypt("fake-profile-abc123", aad(brand_id))
        spec = mod("app.providers.publishers.base").PostSpec(
            workspace_id=uuid.uuid4(),
            brand_id=brand_id,
            post_id=uuid.uuid4(),
            post_variant_id=uuid.uuid4(),
            platform="instagram",
            caption="c",
            first_comment=None,
            link=None,
            alt_text="a",
            ai_generated=False,
            scheduled_for=datetime.now(UTC),
            media=None,
            aggregator_profile_key=blob,
        )
        assert repr(blob) not in repr(spec)
        assert "aggregator_profile_key" not in repr(spec)


MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"slideshow-payload"


async def video_post(r: Rig, platform: str) -> Any:
    """A due, approved post of one platform whose visual is a rendered video (job 046)."""
    s = await r.seed(starts_in=PAST, platforms=(platform,), asset=False)
    asset = mod("app.domain.assets").Asset(
        workspace_id=r.c.workspace_id,
        brand_id=s.brand_id,
        variant="original",
        type="video",
        source="owner",
        name="slideshow.mp4",
        ext="mp4",
        size_bytes=len(MP4),
        width=1080,
        height=1920,
        provider="video_render",
        model="slideshow",
        prompt_used="[]",
    )
    async with AsyncSession(r.engine, expire_on_commit=False) as session:
        session.add(asset)
        await session.commit()
    key = mod("app.providers.storage.keys").asset_key(r.c.workspace_id, s.brand_id, asset.id, "mp4")
    await r.storage.put(key, MP4)
    await set_variant(r.engine, s.variants[platform], asset_id=asset.id, visual_source="owner")
    assert await r.tick() == counts(scheduled=1, claimed=1)
    return s


class TestFR_E2_Video:
    # AC 22 (job 046): a rendered video publishes through MEDIA_RULES or exports
    async def test_fr_e2_22_instagram_publishes_the_video_through_the_aggregator(
        self, committed: Committed, api: tuple[Api, Any]
    ) -> None:
        client, store = api
        r = Rig(committed, store)
        a = Agg(r)
        s = await video_post(r, "instagram")
        await a.link(s.brand_id)
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "published"
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["via_aggregator"]) == ("succeeded", True)
        assert attempt["export_key"] is None
        [request] = a.sent()
        [media_url] = json.loads(request.content)["mediaUrls"]
        assert urlsplit(media_url).path.endswith(".mp4")
        got = await client.client.get(request_target(media_url))
        assert (got.status_code, got.content) == (200, MP4)

    async def test_fr_e2_22_gbp_exports_the_video(self, committed: Committed, storage: Any) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s = await video_post(r, "gbp")
        await a.link(s.brand_id)
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "exported"
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["via_aggregator"]) == ("succeeded", False)
        assert attempt["export_key"] is not None
        archive = zipfile.ZipFile(io.BytesIO(await storage.get(attempt["export_key"])))
        assert archive.read("media.mp4") == MP4
        assert a.sent() == []
