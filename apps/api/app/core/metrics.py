"""Prometheus metrics (NFR-O3): one registry per app, since tests build many apps per process."""

from fastapi import FastAPI
from prometheus_client import CollectorRegistry, Gauge
from prometheus_fastapi_instrumentator import Instrumentator


class JobGauges:
    """Job and queue gauges, refreshed from the jobs table on each scrape (FR-K4)."""

    def __init__(self, registry: CollectorRegistry) -> None:
        self.jobs = Gauge(
            "automarketer_jobs", "Jobs by type and status.", ["type", "status"], registry=registry
        )
        self.queue_depth = Gauge(
            "automarketer_queue_depth", "Queued jobs that are due.", ["type"], registry=registry
        )
        self.queue_oldest_age = Gauge(
            "automarketer_queue_oldest_age_seconds",
            "Seconds since the oldest due queued job became due; 0 when none is due.",
            registry=registry,
        )

    def clear(self) -> None:
        # Cleared on every scrape, so a (type, status) with no rows left disappears.
        self.jobs.clear()
        self.queue_depth.clear()
        self.queue_oldest_age.set(0)


def instrument(app: FastAPI) -> None:
    """Request latency by route template (http_request_duration_seconds) and the job gauges."""
    registry = CollectorRegistry()
    Instrumentator(registry=registry, should_group_untemplated=True).instrument(app)
    app.state.metrics_registry = registry
    app.state.job_gauges = JobGauges(registry)
