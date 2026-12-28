"""NFR-O2: one trace from the API request through the queue to the job and its outbound calls."""

import re
import threading
import time
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import tracing
from app.core.errors import AppError
from app.core.middleware import RequestContextMiddleware
from app.core.safe_http import FetchError, SafeHttpClient
from app.core.settings import Settings
from app.workers.queue import JobContext, JobQueue
from app.workers.runner import Worker
from tests.conftest import Committed

TRACE_ID = re.compile(r"[0-9a-f]{32}")


@pytest.fixture
def spans(monkeypatch: pytest.MonkeyPatch) -> Iterator[InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(tracing, "_provider", provider)
    yield exporter
    provider.shutdown()


def named(spans: InMemorySpanExporter, name: str) -> ReadableSpan:
    found = [s for s in spans.get_finished_spans() if s.name == name]
    assert len(found) == 1, [s.name for s in spans.get_finished_spans()]
    return found[0]


def ids(span: ReadableSpan) -> tuple[int, int | None]:
    """(trace id, parent span id)"""
    assert span.context is not None
    return span.context.trace_id, span.parent.span_id if span.parent else None


async def resolver(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]


def http(answer: Any) -> SafeHttpClient:
    return SafeHttpClient(resolver=resolver, transport=httpx.MockTransport(answer))


class TestNFR_O2:
    async def test_nfr_o2_every_response_has_its_own_trace_id(self, client: AsyncClient) -> None:
        inbound = f"00-{'a' * 32}-{'b' * 16}-01"
        seen = set()
        for path in ("/health", "/health", "/nowhere"):
            response = await client.get(path, headers={"traceparent": inbound})
            seen.add(response.headers["X-Trace-Id"])
        assert len(seen) == 3
        assert all(TRACE_ID.fullmatch(i) and i not in ("a" * 32, "0" * 32) for i in seen)

    async def test_nfr_o2_the_trace_follows_a_request_into_its_job_and_the_calls_it_makes(
        self, spans: InMemorySpanExporter, committed: Committed
    ) -> None:
        app = FastAPI()
        app.add_middleware(RequestContextMiddleware)

        @app.post("/enqueue/{token}")
        async def enqueue(token: str) -> None:
            async with AsyncSession(committed.engine) as s:
                await JobQueue.enqueue(s, workspace_id=committed.workspace_id, type="traced")
                await s.commit()

        async def handler(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
            async with http(lambda _: httpx.Response(200)) as client:
                await client.get("https://shop.example.com/a?key=s3cret")
            return {}

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            response = await client.post("/enqueue/s3cret")
        assert await Worker(committed.engine, handlers={"traced": handler}).run_once()

        request = named(spans, "POST /enqueue/{token}")
        job, fetch = named(spans, "job traced"), named(spans, "GET")
        assert request.context and job.context
        assert response.headers["X-Trace-Id"] == f"{request.context.trace_id:032x}"
        assert ids(request)[1] is None
        assert ids(job) == (request.context.trace_id, request.context.span_id)
        assert ids(fetch) == (request.context.trace_id, job.context.span_id)
        assert fetch.attributes is not None
        assert fetch.attributes["server.address"] == "shop.example.com"
        assert "s3cret" not in "".join(s.to_json() for s in spans.get_finished_spans())

    async def test_nfr_o2_a_job_nobody_requested_starts_its_own_trace(
        self, spans: InMemorySpanExporter, committed: Committed
    ) -> None:
        async def handler(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
            raise AppError("no_luck", 500, "secret text")

        async with AsyncSession(committed.engine, expire_on_commit=False) as s:
            job = await JobQueue.enqueue(s, workspace_id=committed.workspace_id, type="failing")
            await s.commit()
            assert job.trace_parent is None
        assert await Worker(committed.engine, handlers={"failing": handler}).run_once()
        span = named(spans, "job failing")
        assert ids(span)[1] is None
        assert span.attributes is not None
        assert span.attributes["job_id"] == str(job.id)
        assert span.attributes["error.type"] == "no_luck"
        assert not span.status.is_ok
        assert "secret text" not in span.to_json()

    async def test_nfr_o2_provider_calls_are_spans(
        self, spans: InMemorySpanExporter, committed: Committed, fake_providers: Any
    ) -> None:
        class Out(BaseModel):
            word: str = "x"

        with tracing.span("job x") as current:
            fake_providers.text_providers["fake"].script.append('{"word": "y"}')
            await fake_providers.structured(
                Out, workspace_id=committed.workspace_id, system="s", prompt="private prompt"
            )
        calls = [s for s in spans.get_finished_spans() if s.name != "job x"]
        assert calls
        for call in calls:
            assert ids(call) == (
                current.get_span_context().trace_id,
                current.get_span_context().span_id,
            )
            assert call.attributes is not None
            assert call.attributes["gen_ai.provider.name"]
            assert "private prompt" not in call.to_json()

    async def test_nfr_o2_a_failed_call_keeps_only_the_error_class(
        self, spans: InMemorySpanExporter
    ) -> None:
        def down(_: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("secret host text")

        async with http(down) as client:
            with pytest.raises(FetchError):
                await client.get("https://shop.example.com/")
        span = named(spans, "GET")
        assert span.attributes is not None
        assert span.attributes["error.type"] == "FetchError"
        assert span.events == ()
        assert "secret host text" not in span.to_json()

    def test_nfr_o2_without_an_endpoint_nothing_is_recorded(self) -> None:
        settings = Settings(_env_file=None, otel_exporter_otlp_endpoint="")
        assert settings.otel_exporter_otlp_endpoint is None
        tracing.init_tracing(settings, "api")
        with tracing.span("x") as current:
            assert not current.is_recording()
            assert tracing.trace_id(current) != "0" * 32

    def test_nfr_o2_with_an_endpoint_spans_are_recorded(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        made: list[str] = []

        class Exporter(InMemorySpanExporter):
            def __init__(self, endpoint: str) -> None:
                super().__init__()
                made.append(endpoint)

        monkeypatch.setattr(tracing, "OTLPSpanExporter", Exporter)
        monkeypatch.setattr(tracing, "_provider", tracing._provider)  # put back afterwards
        settings = Settings(_env_file=None, otel_exporter_otlp_endpoint="http://collector:4318/")
        tracing.init_tracing(settings, "worker")
        assert made == ["http://collector:4318/v1/traces"]
        with tracing.span("x") as current:
            assert current.is_recording()
        tracing.flush()
        assert tracing._provider.resource.attributes["service.name"] == "automarketer-worker"

    def test_nfr_o2_a_collector_that_hangs_does_not_hold_up_the_stop(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        never = threading.Event()

        class Stuck:
            def force_flush(self) -> None:
                never.wait(30)

        monkeypatch.setattr(tracing, "_provider", Stuck())
        monkeypatch.setattr(tracing, "FLUSH_SECONDS", 0.05)
        started = time.monotonic()
        tracing.flush()
        never.set()
        assert time.monotonic() - started < 5

    def test_nfr_o2_a_made_up_method_is_not_recorded(self) -> None:
        assert [tracing.method(m) for m in ("GET", "SEKRIT")] == ["GET", "_OTHER"]

    @pytest.mark.parametrize(
        "value", ["collector:4318", "ftp://c", "http://u:p@c", "http://:p@c", "http://c?key=1"]
    )
    def test_nfr_o2_a_bad_endpoint_stops_the_start(self, value: str) -> None:
        with pytest.raises(ValueError, match="must be an http"):
            Settings(_env_file=None, otel_exporter_otlp_endpoint=value)


def test_nfr_o2_a_traceparent_fits_the_job_column() -> None:
    with tracing.span("x"):
        value = tracing.traceparent()
    assert value is not None and len(value) == 55
    assert tracing.traceparent() is None
    assert uuid.UUID(value.split("-")[1])
