import importlib
import os
import uuid
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.core.security import hash_token, new_session_token
from app.main import app
from tests.helpers import SignIn, accounts, alembic_config, client_for, make_app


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
