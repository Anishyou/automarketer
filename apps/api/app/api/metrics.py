"""GET /metrics (NFR-O3): Prometheus text, behind METRICS_TOKEN; 404 while it is unset."""

import asyncio
import hmac

import structlog
from fastapi import APIRouter, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.exceptions import HTTPException

from app.core.errors import AppError
from app.services import jobs

log = structlog.get_logger()

router = APIRouter()


@router.get("/metrics", response_class=Response)
async def metrics(request: Request) -> Response:
    _check_token(request)  # before any DB read or rendering
    gauges = request.app.state.job_gauges
    gauges.clear()
    try:
        async with asyncio.timeout(2), request.app.state.engine.connect() as conn:
            stats = await jobs.queue_stats(conn)
    except Exception as exc:
        # Type name only: the error text can carry the host or URL (as in /ready).
        log.warning("metrics_db_failed", error=type(exc).__name__)
    else:
        for (job_type, status), n in stats.jobs.items():
            gauges.jobs.labels(type=job_type, status=status).set(n)
        for job_type, n in stats.queue_depth.items():
            gauges.queue_depth.labels(type=job_type).set(n)
        gauges.queue_oldest_age.set(stats.queue_oldest_age_seconds)
    body = generate_latest(request.app.state.metrics_registry)
    return Response(content=body, media_type=CONTENT_TYPE_LATEST)


def _check_token(request: Request) -> None:
    expected = request.app.state.metrics_token
    if expected is None:
        raise HTTPException(404)  # the unknown-route envelope: metrics are off
    scheme, _, presented = request.headers.get("authorization", "").partition(" ")
    # Bytes: compare_digest raises TypeError on non-ASCII str.
    if scheme.lower() != "bearer" or not hmac.compare_digest(
        presented.encode(), expected.get_secret_value().encode()
    ):
        raise AppError(
            "unauthenticated",
            401,
            "A valid metrics token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
