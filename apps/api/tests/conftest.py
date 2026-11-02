import importlib
import os
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.main import app
from tests.helpers import accounts, alembic_config, client_for, make_app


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
