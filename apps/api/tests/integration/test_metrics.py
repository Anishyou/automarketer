import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from prometheus_client.parser import text_string_to_metric_families
from prometheus_client.samples import Sample

from tests.conftest import Committed
from tests.helpers import add_job, client_for, make_app, sql

TOKEN = "k3y_" + "AbCdEfGh" * 4  # 36 ASCII characters
BEARER = {"Authorization": f"Bearer {TOKEN}"}
DEAD_DB = "postgresql+asyncpg://u:p@127.0.0.1:1/x"
DURATION = "http_request_duration_seconds"


def samples(body: str) -> list[Sample]:
    return [s for family in text_string_to_metric_families(body) for s in family.samples]


def family_names(body: str) -> set[str]:
    return {family.name for family in text_string_to_metric_families(body)}


def count(body: str, handler: str) -> float:
    return sum(
        s.value
        for s in samples(body)
        if s.name == f"{DURATION}_count" and s.labels.get("handler") == handler
    )


def value_of(body: str, name: str, **labels: str) -> list[float]:
    return [
        s.value
        for s in samples(body)
        if s.name == name and all(s.labels.get(k) == v for k, v in labels.items())
    ]


def log_events(out: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for raw in out.splitlines():
        try:
            parsed = json.loads(raw)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            found.append(parsed)
    return found


async def scrape(c: AsyncClient) -> str:
    response = await c.get("/metrics", headers=BEARER)
    assert response.status_code == 200
    return response.text


class TestNFR_O3:
    async def test_nfr_o3_8_metrics_is_prometheus_text(self, database_url: str) -> None:
        app = make_app(database_url=database_url, metrics_token=TOKEN)
        async with client_for(app) as c:
            await c.get("/health")
            response = await c.get("/metrics", headers=BEARER)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/plain; version=")
        assert DURATION in family_names(response.text)

    async def test_nfr_o3_9_latency_is_labelled_by_route_template(self, database_url: str) -> None:
        app = make_app(database_url=database_url, metrics_token=TOKEN)
        job_id = uuid.uuid4()
        stray = uuid.uuid4()
        async with client_for(app) as c:
            assert (await c.get("/health")).status_code == 200
            assert (await c.get(f"/v1/jobs/{job_id}")).status_code == 401
            assert (await c.get(f"/nope/{stray}")).status_code == 404
            body = await scrape(c)
        assert count(body, "/health") == 1
        assert count(body, "/v1/jobs/{job_id}") == 1
        assert count(body, "none") == 1
        assert str(job_id) not in body
        assert str(stray) not in body
        methods = {s.labels["method"] for s in samples(body) if s.name == f"{DURATION}_count"}
        assert "GET" in methods

    async def test_nfr_o3_10_each_app_counts_only_its_own_requests(self, database_url: str) -> None:
        first = make_app(database_url=database_url, metrics_token=TOKEN)
        second = make_app(database_url=database_url, metrics_token=TOKEN)
        assert first.state.metrics_registry is not second.state.metrics_registry
        async with client_for(first) as a, client_for(second) as b:
            await a.get("/health")
            await a.get("/health")
            await b.get("/health")
            body_a = await scrape(a)
            body_b = await scrape(b)
        assert count(body_a, "/health") == 2
        assert count(body_b, "/health") == 1

    async def test_nfr_o3_11_job_counts_queue_depth_and_age(
        self, committed: Committed, migrated_database_url: str
    ) -> None:
        ws = committed.workspace_id
        now = datetime.now(UTC)
        await add_job(committed.engine, ws, run_after=now - timedelta(minutes=20))
        await add_job(committed.engine, ws, run_after=now + timedelta(hours=1))
        dead = await add_job(committed.engine, ws)
        await sql(committed.engine, "UPDATE jobs SET status = 'dead' WHERE id = :i", i=dead)
        app = make_app(database_url=migrated_database_url, metrics_token=TOKEN)
        async with client_for(app) as c:
            body = await scrape(c)
            assert value_of(body, "automarketer_jobs", type="noop", status="queued") == [2]
            assert value_of(body, "automarketer_jobs", type="noop", status="dead") == [1]
            assert value_of(body, "automarketer_queue_depth", type="noop") == [1]
            (age,) = value_of(body, "automarketer_queue_oldest_age_seconds")
            assert 1200 <= age < 1300
            await sql(committed.engine, "DELETE FROM jobs WHERE workspace_id = :w", w=ws)
            body = await scrape(c)
        assert value_of(body, "automarketer_jobs", type="noop") == []
        assert value_of(body, "automarketer_queue_depth", type="noop") == []
        assert value_of(body, "automarketer_queue_oldest_age_seconds") == [0]

    async def test_nfr_o3_12_database_down_still_serves_http_metrics(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        app = make_app(database_url=DEAD_DB, metrics_token=TOKEN)
        async with client_for(app) as c:
            await c.get("/health")
            response = await c.get("/metrics", headers=BEARER)
        assert response.status_code == 200
        assert DURATION in family_names(response.text)
        assert not [s for s in samples(response.text) if s.name == "automarketer_jobs"]
        assert "127.0.0.1" not in response.text
        assert "postgresql" not in response.text
        failed = [
            e for e in log_events(capsys.readouterr().out) if e.get("event") == "metrics_db_failed"
        ]
        assert len(failed) == 1
        assert isinstance(failed[0]["error"], str)
        assert "127.0.0.1" not in json.dumps(failed[0])

    async def test_nfr_o3_14_unset_token_answers_like_an_unknown_route(
        self, database_url: str
    ) -> None:
        app = make_app(database_url=database_url)
        assert "/metrics" in app.openapi()["paths"]
        async with client_for(app) as c:
            unknown = (await c.get("/nope")).json()
            plain = await c.get("/metrics")
            with_header = await c.get("/metrics", headers=BEARER)
        for response in (plain, with_header):
            assert response.status_code == 404
            body = response.json()
            assert body["error"]["code"] == "not_found"
            assert DURATION not in response.text
            assert "automarketer_" not in response.text
            assert {**body, "error": {**body["error"], "request_id": None}} == {
                **unknown,
                "error": {**unknown["error"], "request_id": None},
            }

    async def test_nfr_o3_15_bad_credentials_get_401_and_no_metrics(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        other = "Q" * len(TOKEN)
        non_ascii = "ü" + TOKEN[1:]
        cases: list[tuple[str, bytes | str, str]] = [
            ("missing", "", ""),
            ("basic", f"Basic {TOKEN}", TOKEN),
            ("bearer without token", "Bearer", ""),
            ("bearer empty token", "Bearer ", ""),
            ("different token", f"Bearer {other}", other),
            ("suffix", f"Bearer {TOKEN}x", TOKEN + "x"),
            ("truncated", f"Bearer {TOKEN[:-1]}", TOKEN[:-1]),
            ("non-ascii", f"Bearer {non_ascii}".encode(), non_ascii[1:]),
        ]
        app = make_app(database_url=DEAD_DB, metrics_token=TOKEN)
        async with client_for(app) as c:
            for label, header, presented in cases:
                headers: Any = {"Authorization": header} if header else {}
                response = await c.get("/metrics", headers=headers)
                assert response.status_code == 401, label
                assert response.headers["www-authenticate"] == "Bearer", label
                assert response.json()["error"]["code"] == "unauthenticated", label
                assert DURATION not in response.text, label
                assert "automarketer_" not in response.text, label
                assert TOKEN not in response.text, label
                if presented:
                    assert presented not in response.text, label
            out = capsys.readouterr().out
            assert not [e for e in log_events(out) if e.get("event") == "metrics_db_failed"]
            assert TOKEN not in out
            assert (await c.get("/metrics", headers=BEARER)).status_code == 200
        control = capsys.readouterr().out
        assert [e for e in log_events(control) if e.get("event") == "metrics_db_failed"]
        assert TOKEN not in control

    async def test_nfr_o3_15_scheme_is_case_insensitive(self, database_url: str) -> None:
        app = make_app(database_url=database_url, metrics_token=TOKEN)
        async with client_for(app) as c:
            response = await c.get("/metrics", headers={"Authorization": f"bearer {TOKEN}"})
        assert response.status_code == 200
        assert DURATION in family_names(response.text)
