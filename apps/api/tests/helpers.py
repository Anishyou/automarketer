"""Test helpers. Names from the not-yet-written app are looked up dynamically."""

import asyncio
import importlib
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import sentry_sdk
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sentry_sdk.transport import Transport
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.settings import Settings

SignIn = Callable[[str | None], Awaitable[str]]


def make_app(**overrides: Any) -> FastAPI:
    """create_app(Settings(_env_file=None, **overrides)), called inside the test."""
    app: FastAPI = importlib.import_module("app.main").create_app(
        Settings(_env_file=None, **overrides)
    )
    return app


def app_error(*args: Any, **kwargs: Any) -> Exception:
    err: Exception = importlib.import_module("app.core.errors").AppError(*args, **kwargs)
    return err


def client_for(app: FastAPI, *, raise_app_exceptions: bool = True) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions),
        base_url="http://test",
    )


API_ROOT = Path(__file__).resolve().parent.parent


def accounts() -> Any:
    """app.domain.accounts, imported at call time (the module does not exist before the build)."""
    return importlib.import_module("app.domain.accounts")


def alembic_config(url: str | None = None) -> Config:
    """Alembic config for apps/api; with url, env.py migrates that database instead of settings."""
    cfg = Config(str(API_ROOT / "alembic.ini"))
    if url is not None:
        cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


def as_(token: str) -> dict[str, str]:
    return {"Cookie": f"am_session={token}"}


def queue_cls() -> Any:
    """app.workers.queue.JobQueue, imported at call time."""
    return importlib.import_module("app.workers.queue").JobQueue


def make_worker(engine: AsyncEngine, **kwargs: Any) -> Any:
    """app.workers.runner.Worker(engine, **kwargs); fast polling unless told otherwise."""
    kwargs.setdefault("poll_interval", 0.05)
    return importlib.import_module("app.workers.runner").Worker(engine, **kwargs)


def default_handlers() -> dict[str, Any]:
    """A copy of the real HANDLERS registry (tests never mutate the global one)."""
    registry: dict[str, Any] = dict(importlib.import_module("app.workers.handlers").HANDLERS)
    return registry


async def add_job(
    engine: AsyncEngine,
    workspace_id: uuid.UUID,
    type: str = "noop",  # noqa: A002
    payload: dict[str, Any] | None = None,
    **kwargs: Any,
) -> uuid.UUID:
    """Enqueue and commit; extra kwargs go to JobQueue.enqueue. Returns the job id."""
    async with AsyncSession(engine, expire_on_commit=False) as session:
        job = await queue_cls().enqueue(
            session, workspace_id=workspace_id, type=type, payload=payload or {}, **kwargs
        )
        await session.commit()
        job_id: uuid.UUID = job.id
        return job_id


async def sql(engine: AsyncEngine, statement: str, **params: Any) -> None:
    """Run one statement and commit."""
    async with engine.begin() as conn:
        await conn.execute(text(statement), params)


async def job_row(engine: AsyncEngine, job_id: uuid.UUID) -> dict[str, Any]:
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT * FROM jobs WHERE id = :i"), {"i": job_id})
        return dict(result.one()._mapping)


async def wait_until(
    check: Callable[[], Awaitable[Any]],
    *,
    timeout: float = 10.0,  # noqa: ASYNC109
    interval: float = 0.05,
) -> Any:
    """Poll `check` until it returns something truthy; fail the test at the deadline."""
    deadline = time.monotonic() + timeout
    while True:
        value = await check()
        if value:
            return value
        if time.monotonic() > deadline:
            raise AssertionError("condition not met before the deadline")
        await asyncio.sleep(interval)


async def wait_for_status(
    engine: AsyncEngine,
    job_id: uuid.UUID,
    *statuses: str,
    timeout: float = 10.0,  # noqa: ASYNC109
) -> dict[str, Any]:
    async def check() -> dict[str, Any] | None:
        row = await job_row(engine, job_id)
        return row if row["status"] in statuses else None

    found: dict[str, Any] = await wait_until(check, timeout=timeout)
    return found


def storage_mod(name: str) -> Any:
    """app.providers.storage[.<name>], imported at call time (base, keys, local, s3)."""
    return importlib.import_module("app.providers.storage" + (f".{name}" if name else ""))


WS_ID = uuid.UUID("0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b")
BRAND_ID = uuid.UUID("0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5c")
ASSET_ID = uuid.UUID("0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5d")
VALID_KEY = f"ws/{WS_ID}/brand/{BRAND_ID}/asset/{ASSET_ID}.jpg"

# Every key validate_key must reject (spec AC 2); the storage classes must reject them too.
BAD_KEYS: dict[str, str] = {
    "relative_traversal": "../etc/passwd",
    "absolute_path": "/etc/passwd",
    "dotdot_inside_prefix": "ws/../../x",
    "dotdot_workspace": f"ws/../brand/{BRAND_ID}/asset/{ASSET_ID}.jpg",
    "dotdot_brand": f"ws/{WS_ID}/brand/../asset/{ASSET_ID}.jpg",
    "dotdot_asset": f"ws/{WS_ID}/brand/{BRAND_ID}/asset/...jpg",
    "backslash": VALID_KEY.replace("/asset/", "\\asset\\"),
    "nul": VALID_KEY.replace(".jpg", "\x00.jpg"),
    "trailing_newline": VALID_KEY + "\n",
    "uppercase_uuids": f"ws/{str(WS_ID).upper()}/brand/{BRAND_ID}/asset/{ASSET_ID}.jpg",
}


SENTRY_TEST_DSN = "https://public@example.invalid/1"  # never contacted: tests pass a transport


class CapturingTransport(Transport):
    """In-memory Sentry transport: keeps every envelope instead of sending it."""

    def __init__(self) -> None:
        super().__init__()
        self.envelopes: list[Any] = []

    def capture_envelope(self, envelope: Any) -> None:
        self.envelopes.append(envelope)

    @property
    def events(self) -> list[dict[str, Any]]:
        found = (env.get_event() for env in self.envelopes)
        return [event for event in found if event is not None]

    @property
    def raw(self) -> bytes:
        """Every envelope as sent, serialised."""
        return b"".join(env.serialize() for env in self.envelopes)


def reset_sentry() -> None:
    """No active Sentry client on any scope, so one test's init never leaks into the next."""
    for scope in (
        sentry_sdk.get_global_scope(),
        sentry_sdk.get_isolation_scope(),
        sentry_sdk.get_current_scope(),
    ):
        scope.clear()
        scope.set_client(None)


def sentry_mod() -> Any:
    """app.core.sentry, imported at call time (the module does not exist before the build)."""
    return importlib.import_module("app.core.sentry")
