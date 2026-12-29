import asyncio
import importlib
import os
import uuid
from collections.abc import AsyncIterator, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.core.security import hash_token, new_session_token
from app.main import app
from tests.helpers import SignIn, accounts, alembic_config, client_for, make_app


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Keeps every nth test when tests/parallel.py runs this process as one of several."""
    if shard := os.environ.get("TEST_SHARD"):
        n, of = map(int, shard.split("/"))
        items[:] = items[n::of]


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """DATABASE_URL if set, else a throwaway testcontainers Postgres. Only DB tests request it."""
    if url := os.environ.get("DATABASE_URL"):
        yield url
        return
    from testcontainers.postgres import PostgresContainer

    try:
        pg = PostgresContainer("postgres:16", driver="asyncpg")
        pg.start()
    except Exception as exc:  # no Docker daemon: skip DB tests instead of erroring
        pytest.skip(f"no database available: {type(exc).__name__}")
    try:
        yield pg.get_connection_url()
    finally:
        pg.stop()


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture(scope="session")
def migrated_database_url(database_url: str) -> str:
    """Runs the real Alembic migrations once per session (never Base.metadata.create_all)."""
    command.upgrade(alembic_config(database_url), "head")
    return database_url


@pytest.fixture
async def db_session(migrated_database_url: str) -> AsyncIterator[AsyncSession]:
    """Session inside an outer transaction that is always rolled back; commit() is safe."""
    engine = create_async_engine(migrated_database_url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            outer = await conn.begin()
            session = AsyncSession(
                bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
            )
            try:
                yield session
            finally:
                await session.close()
                await outer.rollback()
    finally:
        await engine.dispose()


@pytest.fixture
async def workspace(db_session: AsyncSession) -> Any:
    ws = accounts().Workspace(name="Nori Kitchen")
    db_session.add(ws)
    await db_session.flush()
    return ws


@pytest.fixture
async def user(db_session: AsyncSession, workspace: Any) -> Any:
    """A user with an owner Membership in `workspace`."""
    mod = accounts()
    u = mod.User(email="maya@example.com")
    db_session.add(u)
    await db_session.flush()
    db_session.add(mod.Membership(workspace_id=workspace.id, user_id=u.id, role=mod.Role.owner))
    await db_session.flush()
    return u


@pytest.fixture
async def auth_client(db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    """get_db yields db_session; https base URL so Secure cookies round-trip."""
    app = make_app()

    async def override() -> AsyncIterator[AsyncSession]:
        yield db_session

    get_db = importlib.import_module("app.db.session").get_db
    app.dependency_overrides[get_db] = override
    async with client_for(app) as c:
        c.base_url = httpx.URL("https://test")
        yield c


@pytest.fixture
async def sign_in(db_session: AsyncSession, workspace: Any) -> SignIn:
    """sign_in(role) -> session token of a new user with that role in `workspace`;
    sign_in(None) -> a signed-in user with no membership anywhere."""
    mod = accounts()

    async def make(role: str | None) -> str:
        u = mod.User(email=f"{uuid.uuid4().hex}@example.com")
        db_session.add(u)
        await db_session.flush()
        if role is not None:
            db_session.add(
                mod.Membership(workspace_id=workspace.id, user_id=u.id, role=mod.Role(role))
            )
        token = new_session_token()
        db_session.add(
            mod.UserSession(
                user_id=u.id,
                token_hash=hash_token(token),
                expires_at=datetime.now(UTC) + timedelta(days=14),
            )
        )
        await db_session.flush()
        return token

    return make


@dataclass
class Committed:
    """Real committed data, visible to other connections (workers, lock holders, subprocesses)."""

    engine: AsyncEngine
    workspace_id: uuid.UUID

    async def sign_in(self, role: str) -> str:
        """Session token of a new committed user with `role` in the committed workspace."""
        mod = accounts()
        token = new_session_token()
        async with AsyncSession(self.engine, expire_on_commit=False) as s:
            u = mod.User(email=f"{uuid.uuid4().hex}@committed.test")
            s.add(u)
            await s.flush()
            s.add(mod.Membership(workspace_id=self.workspace_id, user_id=u.id, role=mod.Role(role)))
            s.add(
                mod.UserSession(
                    user_id=u.id,
                    token_hash=hash_token(token),
                    expires_at=datetime.now(UTC) + timedelta(days=14),
                )
            )
            await s.commit()
        return token


@pytest.fixture
async def committed(migrated_database_url: str) -> AsyncIterator[Committed]:
    """An engine on the migrated database and a committed workspace. Teardown deletes the
    workspace (ON DELETE CASCADE removes its jobs and memberships) and committed test users."""
    engine = create_async_engine(migrated_database_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as s:
            ws = accounts().Workspace(name="Committed Kitchen")
            s.add(ws)
            await s.commit()
        try:
            yield Committed(engine, ws.id)
        finally:
            async with engine.begin() as conn:
                await conn.execute(text("DELETE FROM workspaces WHERE id = :i"), {"i": ws.id})
                # Daily cap counters (FR-L3) have no workspace FK.
                await conn.execute(
                    text("DELETE FROM rate_limits WHERE key LIKE :k"), {"k": f"quota:%:{ws.id}"}
                )
                await conn.execute(text("DELETE FROM users WHERE email LIKE '%@committed.test'"))
    finally:
        await engine.dispose()


@pytest.fixture
def fake_providers(committed: Committed) -> Any:
    """A ProviderRegistry on the committed engine with only the fake text provider."""
    registry = importlib.import_module("app.providers.registry")
    fake = importlib.import_module("app.providers.text.fake")
    return registry.ProviderRegistry(
        committed.engine,
        text_providers={"fake": fake.FakeTextProvider()},
        default=registry.Route("fake", "fake"),
    )


def _admin(url: str, statement: str) -> None:
    """One AUTOCOMMIT statement on `url`'s server, on its own loop in its own thread."""

    async def go() -> None:
        admin = create_async_engine(url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
        try:
            async with admin.connect() as conn:
                await conn.execute(text(statement))
        finally:
            await admin.dispose()

    with ThreadPoolExecutor(1) as pool:
        pool.submit(asyncio.run, go()).result()


@pytest.fixture(scope="session")
def scratch_template_url(database_url: str) -> Iterator[str]:
    """A migrated template database `tpl_<hex>` on the database_url server."""
    name = f"tpl_{uuid.uuid4().hex[:12]}"
    server = make_url(database_url)
    _admin(server.render_as_string(hide_password=False), f'CREATE DATABASE "{name}"')
    url = server.set(database=name).render_as_string(hide_password=False)
    try:
        command.upgrade(alembic_config(url), "head")
        yield url
    finally:
        _admin(
            server.render_as_string(hide_password=False),
            f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)',
        )


@pytest.fixture
async def scratch_engine(
    database_url: str, scratch_template_url: str
) -> AsyncIterator[AsyncEngine]:
    """An engine on a fresh, empty, migrated copy of the template, dropped afterwards. Tests that
    count or delete rows use it, never the DATABASE_URL database."""
    template = make_url(scratch_template_url).database
    name = f"scr_{uuid.uuid4().hex[:12]}"
    server = make_url(database_url)
    admin = create_async_engine(server, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        async with admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}" TEMPLATE "{template}"'))
        engine = create_async_engine(server.set(database=name), hide_parameters=True)
        try:
            yield engine
        finally:
            await engine.dispose()
            async with admin.connect() as conn:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    finally:
        await admin.dispose()
