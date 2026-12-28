"""The per-user request limit on every signed-in route (NFR-S7): a token bucket in Postgres."""

import asyncio
import re
import uuid
from datetime import timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.main import app
from app.services import rate_limit
from tests.api.test_route_protection import MUTATING, PUBLIC, operations
from tests.conftest import Committed
from tests.helpers import SignIn, as_, sql

ME = "/v1/me"


async def user_id_of(client: AsyncClient, token: str) -> str:
    return str((await client.get(ME, headers=as_(token))).json()["id"])


async def drain(db: AsyncSession, user_id: str) -> None:
    """Empties the user's bucket: its arrival time is a whole burst ahead."""
    await db.execute(
        text("UPDATE rate_limits SET window_start = now() + :burst WHERE key = :k"),
        {
            "burst": rate_limit.REQUEST_BUCKET_CAPACITY * rate_limit.REQUEST_BUCKET_INTERVAL,
            "k": f"requests:user:{user_id}",
        },
    )


class TestNFR_S7:
    async def test_nfr_s7_a_burst_passes_then_429_with_retry_after(
        self, auth_client: AsyncClient, sign_in: SignIn, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rate_limit, "REQUEST_BUCKET_CAPACITY", 3)
        token = await sign_in("owner")
        for _ in range(3):
            assert (await auth_client.get(ME, headers=as_(token))).status_code == 200
        over = await auth_client.get(ME, headers=as_(token))
        assert over.status_code == 429
        assert over.json()["error"]["code"] == "rate_limited"
        assert over.json()["error"]["message"] == "Too many requests"
        assert over.headers["Retry-After"] == "1"

    async def test_nfr_s7_concurrent_requests_cannot_overdraw(
        self, committed: Committed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rate_limit, "REQUEST_BUCKET_CAPACITY", 3)
        monkeypatch.setattr(rate_limit, "REQUEST_BUCKET_INTERVAL", timedelta(minutes=1))
        key = f"user:{uuid.uuid4()}"

        async def request() -> bool:
            async with AsyncSession(committed.engine) as s:
                try:
                    await rate_limit.limit_requests(s, key)
                except AppError as exc:
                    assert exc.status == 429
                    return False
                return True

        try:
            assert sum(await asyncio.gather(*(request() for _ in range(10)))) == 3
        finally:
            await sql(
                committed.engine, "DELETE FROM rate_limits WHERE key = :k", k=f"requests:{key}"
            )

    async def test_nfr_s7_the_bucket_refills(
        self, auth_client: AsyncClient, sign_in: SignIn, db_session: AsyncSession
    ) -> None:
        token = await sign_in("owner")
        user_id = await user_id_of(auth_client, token)
        await drain(db_session, user_id)
        assert (await auth_client.get(ME, headers=as_(token))).status_code == 429
        await db_session.execute(
            text(
                "UPDATE rate_limits SET window_start = window_start - interval '200 milliseconds' "
                "WHERE key = :k"
            ),
            {"k": f"requests:user:{user_id}"},
        )
        assert (await auth_client.get(ME, headers=as_(token))).status_code == 200
        assert (await auth_client.get(ME, headers=as_(token))).status_code == 429

    async def test_nfr_s7_every_signed_in_route_is_limited(
        self, auth_client: AsyncClient, sign_in: SignIn, db_session: AsyncSession
    ) -> None:
        token = await sign_in("owner")
        await drain(db_session, await user_id_of(auth_client, token))
        unlimited = []
        for method, path in set(operations(app)) - PUBLIC:
            url = re.sub(r"\{[^}]+\}", lambda _: str(uuid.uuid4()), path)
            body: dict[str, Any] | None = {} if method in MUTATING else None
            response = await auth_client.request(method, url, json=body, headers=as_(token))
            if response.status_code != 429 or "Retry-After" not in response.headers:
                unlimited.append((method, path, response.status_code))
        assert unlimited == []

    async def test_nfr_s7_users_do_not_share_a_bucket_and_sessions_do(
        self, auth_client: AsyncClient, db_session: AsyncSession, sign_in: SignIn
    ) -> None:
        creds = {"email": "limit@example.com", "password": "correct horse battery"}
        user_id = (await auth_client.post("/v1/auth/signup", json=creds)).json()["id"]
        assert (await auth_client.get(ME)).status_code == 200
        await drain(db_session, user_id)
        assert (await auth_client.post("/v1/auth/login", json=creds)).status_code == 200
        assert (await auth_client.get(ME)).status_code == 429  # the new session
        auth_client.cookies.clear()
        other = await sign_in("owner")
        assert (await auth_client.get(ME, headers=as_(other))).status_code == 200

    async def test_nfr_s7_a_call_without_a_session_stores_nothing(
        self, auth_client: AsyncClient, db_session: AsyncSession
    ) -> None:
        rows = text("SELECT count(*) FROM rate_limits")
        before = await db_session.scalar(rows)
        assert (await auth_client.get(ME, headers=as_("made-up"))).status_code == 401
        assert await db_session.scalar(rows) == before
