"""OpenTelemetry traces (NFR-O2): one trace from an API request through the queue to the job and its
outbound calls. Spans are made by hand through `span()`, never by an auto-instrumentation, so no
URL, token, SQL or exception text can reach a collector. Without OTEL_EXPORTER_OTLP_ENDPOINT
nothing is recorded or sent, but the ids still exist, for X-Trace-Id and logs."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal

from opentelemetry import context, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ALWAYS_OFF
from opentelemetry.trace import Span, SpanKind, Status, StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from app.core.settings import Settings

FLUSH_MS = 5000

_propagator = TraceContextTextMapPropagator()
# Not OpenTelemetry's global provider, which can be set only once per process.
_provider = TracerProvider(sampler=ALWAYS_OFF)


def init_tracing(settings: Settings, component: Literal["api", "worker"]) -> None:
    """The SDK reads the rest from the standard variables, such as OTEL_EXPORTER_OTLP_HEADERS and
    OTEL_TRACES_SAMPLER."""
    global _provider
    if settings.otel_exporter_otlp_endpoint is None:
        _provider = TracerProvider(sampler=ALWAYS_OFF)
        return
    _provider = TracerProvider(
        resource=Resource.create({"service.name": f"automarketer-{component}"})
    )
    endpoint = f"{settings.otel_exporter_otlp_endpoint.rstrip('/')}/v1/traces"
    _provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))


def flush() -> None:
    """Sends what is still buffered, before the process ends."""
    _provider.force_flush(FLUSH_MS)


@contextmanager
def span(
    name: str,
    kind: SpanKind = SpanKind.INTERNAL,
    *,
    root: bool = False,
    parent: str | None = None,
    **attributes: str | int,
) -> Iterator[Span]:
    """The current span while the block runs; a child of the current one, or of the `parent` a job
    was queued with, or of none with `root`. An exception marks it failed with its class name only:
    the text can carry secrets. `__` in an attribute's name stands for a dot."""
    ctx = context.get_current()
    if root or parent is not None:
        carrier = {} if parent is None else {"traceparent": parent}
        ctx = _propagator.extract(carrier, context.Context())
    with _provider.get_tracer("automarketer").start_as_current_span(
        name,
        ctx,
        kind,
        {key.replace("__", "."): value for key, value in attributes.items()},
        record_exception=False,
        set_status_on_exception=False,
    ) as current:
        try:
            yield current
        except Exception as exc:
            fail(current, type(exc).__name__)
            raise


def fail(current: Span, error: str) -> None:
    current.set_attribute("error.type", error)
    current.set_status(Status(StatusCode.ERROR))


def trace_id(current: Span) -> str:
    return trace.format_trace_id(current.get_span_context().trace_id)


def traceparent() -> str | None:
    """The current span as a W3C traceparent, to store with a job; None outside a span."""
    carrier: dict[str, str] = {}
    _propagator.inject(carrier)
    return carrier.get("traceparent")
