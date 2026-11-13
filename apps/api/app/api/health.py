import asyncio
from collections.abc import Awaitable

import structlog
from fastapi import APIRouter, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.errors import AppError
from app.services import jobs

log = structlog.get_logger()

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request) -> dict[str, object]:
    engine: AsyncEngine = request.app.state.engine
    queue_age: int | None = None

    async def queue() -> None:
        nonlocal queue_age
        async with engine.connect() as conn:
            age = await jobs.oldest_queued_age_seconds(conn)
        queue_age = int(age)  # set only once nothing is left to time out, so a fail gives null

    checks = {
        "database": await _check("database", _ping(engine)),
        "storage": await _check("storage", request.app.state.storage.check()),
        "queue": await _check("queue", queue()),
    }
    # The age is reported, never judged: old jobs mean the workers are down, not this API.
    if "fail" in checks.values():
        raise AppError(
            "not_ready", 503, "Not ready", {"checks": checks, "queue_oldest_age_seconds": queue_age}
        )
    return {"status": "ok", "checks": checks, "queue_oldest_age_seconds": queue_age}


async def _ping(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))


async def _check(name: str, probe: Awaitable[None]) -> str:
    try:
        async with asyncio.timeout(2):
            await probe
    except Exception as exc:
        # Type name only: the error text can carry the host, URL or bucket.
        log.warning("ready_check_failed", check=name, error=type(exc).__name__)
        return "fail"
    return "ok"
