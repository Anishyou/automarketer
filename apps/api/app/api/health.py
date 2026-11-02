import asyncio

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
    # shortcut: database only; storage (V0-06) and queue (V0-05) checks land with their jobs.
    engine: AsyncEngine = request.app.state.engine
    try:
        async with asyncio.timeout(2), engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        # Type name only: the error text can carry the host or URL.
        log.warning("ready_check_failed", check="database", error=type(exc).__name__)
        raise AppError("not_ready", 503, "Not ready", {"checks": {"database": "fail"}}) from None
    return {"status": "ok", "checks": {"database": "ok"}}
