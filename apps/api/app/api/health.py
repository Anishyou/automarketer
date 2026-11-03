import asyncio
from collections.abc import Awaitable

import structlog
from fastapi import APIRouter, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.errors import AppError

log = structlog.get_logger()

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request) -> dict[str, object]:
    # shortcut: the queue check (V0-05) is still pending; it lands with its own job.
    checks = {
        "database": await _check("database", _ping(request.app.state.engine)),
        "storage": await _check("storage", request.app.state.storage.check()),
    }
    if "fail" in checks.values():
        raise AppError("not_ready", 503, "Not ready", {"checks": checks})
    return {"status": "ok", "checks": checks}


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
