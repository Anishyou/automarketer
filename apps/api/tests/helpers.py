"""Test helpers. Names from the not-yet-written app are looked up dynamically."""

import asyncio
import base64
import importlib
import io
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import sentry_sdk
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from PIL import Image
from sentry_sdk.transport import Transport
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.settings import Settings

SignIn = Callable[[str | None], Awaitable[str]]


# Every variable PROVIDERS=real needs, as env vars (lesson 19: real-mode Settings in tests come
# from here, so a new required variable is added once). Placeholder values only.
REAL_ENV: dict[str, str] = {
    "PROVIDERS": "real",
    "OPENAI_API_KEY": "sk-test-123",
    "SMTP_HOST": "smtp.example.com",
    "EMAIL_FROM": "hi@example.com",
    "TOKEN_ENCRYPTION_KEY": base64.b64encode(b"t" * 32).decode(),
    "AGGREGATOR_API_URL": "https://aggregator.example",
    "AGGREGATOR_API_KEY": "test-api-key",
    "AGGREGATOR_DOMAIN": "automarketer",
    "AGGREGATOR_PRIVATE_KEY": "test-private-key",
    "STORAGE_SIGNING_KEY": "s" * 32,
    "PUBLIC_API_URL": "https://api.example.com",
    "APPROVAL_LINK_KEY": "approval-link-key-" + "k" * 32,
}


def real_settings(**overrides: Any) -> Settings:
    """Settings(_env_file=None) in PROVIDERS=real with every required variable, plus overrides."""
    values: dict[str, Any] = {name.lower(): value for name, value in REAL_ENV.items()}
    return Settings(_env_file=None, **(values | overrides))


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


async def park_notices(engine: AsyncEngine) -> None:
    """Finish every queued publish_notice job, so a worker that has no handler for it (or a test
    counting claims) never takes one (FR-H4 notices)."""
    await sql(
        engine,
        "UPDATE jobs SET status = 'succeeded' WHERE type = 'publish_notice' AND status = 'queued'",
    )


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


@dataclass
class SeededPost:
    """A committed brand, slot, post and one variant per platform (publishing tests, FR-H3)."""

    brand_id: uuid.UUID
    slot_id: uuid.UUID
    post_id: uuid.UUID
    starts_at: datetime
    variants: dict[str, uuid.UUID]
    texts: dict[str, str]
    captions: dict[str, str]
    links: dict[str, str]
    asset_id: uuid.UUID | None
    renditions: dict[str, uuid.UUID] = field(default_factory=dict)


async def seed_post(
    engine: AsyncEngine,
    workspace_id: uuid.UUID,
    *,
    platforms: tuple[str, ...] = ("instagram",),
    status: str = "approved",
    starts_in: timedelta = timedelta(days=3),
    asset: bool = True,
    renditions: tuple[str, ...] = ("4:5", "1:1"),
    asset_deleted: bool = False,
    flags: list[dict[str, Any]] | None = None,
    storage: Any = None,
    brand_id: uuid.UUID | None = None,
) -> SeededPost:
    """Commits the rows in order (brand, assets, slot, post, variants: instagram before facebook).
    With `storage`, every asset row's bytes are stored under its key; with `brand_id`, the post
    goes to that brand instead of a new one."""
    mod = importlib.import_module
    brands, assets = mod("app.domain.brands"), mod("app.domain.assets")
    cal, posts = mod("app.domain.calendar"), mod("app.domain.posts")
    keys = mod("app.providers.storage.keys")
    compose = mod("app.services.post_generation").compose
    starts_at = datetime.now(UTC).replace(microsecond=0) + starts_in
    async with AsyncSession(engine, expire_on_commit=False) as s:
        if brand_id is None:
            brand = brands.Brand(workspace_id=workspace_id, website_url=None)
            s.add(brand)
            await s.commit()
        else:
            brand = await s.get(brands.Brand, brand_id)
        rows: list[Any] = []
        original: Any = None
        if asset:
            original = assets.Asset(
                workspace_id=workspace_id,
                brand_id=brand.id,
                variant="original",
                type="image",
                source="uploaded",
                name="ramen",
                ext="png",
                size_bytes=9,
                deleted_at=datetime.now(UTC) if asset_deleted else None,
            )
            s.add(original)
            await s.commit()
            rows.append(original)
            for variant in renditions:
                child = assets.Asset(
                    workspace_id=workspace_id,
                    brand_id=brand.id,
                    parent_id=original.id,
                    variant=variant,
                    type="image",
                    source="uploaded",
                    name="ramen",
                    ext="png",
                    size_bytes=9,
                )
                s.add(child)
                await s.commit()
                rows.append(child)
        slot = cal.CalendarSlot(
            workspace_id=workspace_id,
            brand_id=brand.id,
            platform=platforms[0],
            starts_at=starts_at,
            pillar="Menu hero",
            format="image",
            idea="Tonkotsu, 18 hours in the pot",
            why_now="First cold week",
            cites_kind="season",
            cites_label="winter",
        )
        s.add(slot)
        await s.commit()
        post = posts.Post(
            workspace_id=workspace_id, brand_id=brand.id, slot_id=slot.id, status=status
        )
        s.add(post)
        await s.commit()
        variants: dict[str, uuid.UUID] = {}
        texts: dict[str, str] = {}
        links: dict[str, str] = {}
        for platform in platforms:
            texts[platform] = f"Tonkotsu ramen for {platform}: 18 hours in the pot, zx7q"
            links[platform] = f"https://nori.example/menu/{platform}-zx7q"
            v = posts.PostVariant(
                workspace_id=workspace_id,
                post_id=post.id,
                platform=platform,
                text=texts[platform],
                hashtags=["ramen", "tonkotsu"],
                alt_text="A bowl of tonkotsu ramen",
                first_comment=None,
                link=links[platform],
                language="en",
                visual_source="uploaded" if asset else "none",
                asset_id=original.id if original is not None else None,
                ai_generated=False,
                visual_reason="An uploaded photo",
                review_flags=list(flags or []),
            )
            s.add(v)
            await s.commit()
            variants[platform] = uuid.UUID(str(v.id))
    if storage is not None:
        for row in rows:
            key = keys.asset_key(workspace_id, brand.id, row.id, "png")
            await storage.put(key, b"png-" + str(row.id).encode())
    return SeededPost(
        brand_id=uuid.UUID(str(brand.id)),
        slot_id=uuid.UUID(str(slot.id)),
        post_id=uuid.UUID(str(post.id)),
        starts_at=starts_at,
        variants=variants,
        texts=texts,
        captions={p: compose(p, texts[p], ["ramen", "tonkotsu"]) for p in platforms},
        links=links,
        asset_id=uuid.UUID(str(original.id)) if original is not None else None,
        renditions={r.variant: uuid.UUID(str(r.id)) for r in rows[1:]},
    )


async def link_brand(
    engine: AsyncEngine,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    platforms: tuple[str, ...] = ("instagram", "facebook", "gbp"),
) -> str:
    """Stores the brand's encrypted profile key (fake-mode SecretBox) and a current social account
    per platform: what a connected brand looks like to `social_accounts.publish_key`."""
    mod = importlib.import_module
    box = mod("app.core.security").secret_box(Settings(_env_file=None))
    key = f"fake-profile-{uuid.uuid4().hex}"
    blob = box.encrypt(key, mod("app.domain.social_accounts").profile_key_aad(brand_id))
    await sql(
        engine,
        "INSERT INTO aggregator_profiles (id, workspace_id, brand_id, profile_key) "
        "VALUES (gen_random_uuid(), :w, :b, :k)",
        w=workspace_id,
        b=brand_id,
        k=blob,
    )
    for platform in platforms:
        await sql(
            engine,
            "INSERT INTO social_accounts "
            "(id, workspace_id, brand_id, platform, handle, consented_at) "
            "VALUES (gen_random_uuid(), :w, :b, :p, 'nori', now())",
            w=workspace_id,
            b=brand_id,
            p=platform,
        )
    return key


async def set_dims(engine: AsyncEngine, asset_id: uuid.UUID, width: int, height: int) -> None:
    await sql(
        engine,
        "UPDATE assets SET width = :w, height = :h WHERE id = :i",
        w=width,
        h=height,
        i=asset_id,
    )


async def delete_asset(engine: AsyncEngine, asset_id: uuid.UUID) -> None:
    await sql(engine, "UPDATE assets SET deleted_at = now() WHERE id = :i", i=asset_id)


def two_half_photo(
    size: tuple[int, int] = (2000, 1000), left: str = "#20C040", right: str = "#F0E020"
) -> bytes:
    """A PNG whose left half is `left` and right half `right`: a crop shows its side."""
    im = Image.new("RGB", size, left)
    im.paste(Image.new("RGB", (size[0] - size[0] // 2, size[1]), right), (size[0] // 2, 0))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()
