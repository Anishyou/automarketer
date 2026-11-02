import os
from collections.abc import AsyncIterator, Iterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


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
