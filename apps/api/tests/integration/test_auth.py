import hashlib
import json
import re
import uuid
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.helpers import API_ROOT

PASSWORD = "correct horse"  # noqa: S105
WRONG = "wrong password"
SIGNUP = "/v1/auth/signup"
LOGIN = "/v1/auth/login"
LOGOUT = "/v1/auth/logout"
ME = "/v1/me"
TOO_MANY = "Too many attempts"
BAD_CREDENTIALS = "That email and password don't match"
COOKIE_FLAGS = ("httponly", "secure", "samesite=lax", "path=/", "max-age=1209600")


async def post(c: AsyncClient, path: str, email: str, password: str = PASSWORD) -> Response:
    c.cookies.clear()
    return await c.post(path, json={"email": email, "password": password})


async def me(c: AsyncClient, token: str | None = None) -> Response:
    c.cookies.clear()
    headers = {"Cookie": f"am_session={token}"} if token is not None else {}
    return await c.get(ME, headers=headers)


async def logout(c: AsyncClient, token: str | None = None) -> Response:
    c.cookies.clear()
    headers = {"Cookie": f"am_session={token}"} if token is not None else {}
    return await c.post(LOGOUT, headers=headers)


def set_cookie(response: Response) -> str:
    cookies = [v for v in response.headers.get_list("set-cookie") if v.startswith("am_session=")]
    assert len(cookies) == 1, response.headers.get_list("set-cookie")
    return cookies[0]


def token_of(response: Response) -> str:
    match = re.match(r"am_session=([^;]+)", set_cookie(response))
    assert match
    return match.group(1)


def error_of(response: Response) -> dict[str, Any]:
    error: dict[str, Any] = response.json()["error"]
    return error


async def scalar(db: AsyncSession, sql: str, **params: Any) -> Any:
    return (await db.execute(text(sql), params)).scalar_one()


class TestFR_A1:
    async def test_fr_a1_1_signup_returns_201_owner_and_cookie(
        self, auth_client: AsyncClient
    ) -> None:
        response = await post(auth_client, SIGNUP, "Maya@Example.com")
        assert response.status_code == 201
        body = response.json()
        assert body["email"] == "maya@example.com"
        assert [m["role"] for m in body["memberships"]] == ["owner"]
        cookie = set_cookie(response).lower()
        for flag in COOKIE_FLAGS:
            assert flag in cookie

    async def test_fr_a1_2_rows_hash_and_token_hash(
        self, auth_client: AsyncClient, db_session: AsyncSession
    ) -> None:
        response = await post(auth_client, SIGNUP, "Maya@Example.com")
        token = token_of(response)
        user_id = uuid.UUID(response.json()["id"])
        hashed = await scalar(
            db_session, "SELECT password_hash FROM users WHERE id = :i", i=user_id
        )
        assert hashed.startswith("$argon2id$")
        owners = await scalar(
            db_session,
            "SELECT count(*) FROM memberships WHERE user_id = :i AND role = 'owner'",
            i=user_id,
        )
        assert owners == 1
        assert await scalar(db_session, "SELECT count(*) FROM workspaces") == 1
        rows = (
            await db_session.execute(
                text("SELECT token_hash, s::text FROM sessions s WHERE user_id = :i"),
                {"i": user_id},
            )
        ).all()
        assert len(rows) == 1
        assert rows[0][0] == hashlib.sha256(token.encode()).hexdigest()
        assert token not in rows[0][1]

    async def test_fr_a1_3_duplicate_email_returns_409(self, auth_client: AsyncClient) -> None:
        assert (await post(auth_client, SIGNUP, "Maya@Example.com")).status_code == 201
        response = await post(auth_client, SIGNUP, "MAYA@example.com")
        assert response.status_code == 409
        error = error_of(response)
        assert error["code"] == "email_taken"
        assert error["message"] == "There's already an account with this email."

    @pytest.mark.parametrize(
        ("email", "password"),
        [
            ("maya@example.com", "x" * 9),
            ("maya@example.com", "x" * 257),
            ("not-an-email", PASSWORD),
            ("mäya@example.com", PASSWORD),
        ],
        ids=["short-password", "long-password", "bad-email", "non-ascii-local-part"],
    )
    async def test_fr_a1_4_invalid_signup_returns_422(
        self, auth_client: AsyncClient, email: str, password: str
    ) -> None:
        response = await post(auth_client, SIGNUP, email, password)
        assert response.status_code == 422
        assert error_of(response)["code"] == "validation_error"

    async def test_fr_a1_4_boundary_passwords_accepted(self, auth_client: AsyncClient) -> None:
        assert (await post(auth_client, SIGNUP, "a@example.com", "x" * 10)).status_code == 201
        assert (await post(auth_client, SIGNUP, "b@example.com", "x" * 256)).status_code == 201

    async def test_fr_a1_6_write_and_lookup_share_normaliser(
        self, auth_client: AsyncClient, db_session: AsyncSession
    ) -> None:
        assert (await post(auth_client, SIGNUP, "maya@exämple.com")).status_code == 201
        assert await scalar(db_session, "SELECT email FROM users") == "maya@xn--exmple-cua.com"
        assert (await post(auth_client, LOGIN, "MAYA@xn--exmple-cua.com")).status_code == 200

    def test_fr_a1_6_no_sql_lower_on_email_in_app(self) -> None:
        offenders: list[str] = []
        for path in (API_ROOT / "app").rglob("*.py"):
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                bare_sql_lower = re.search(r"(?<![\w.])lower\(", line)
                allowed = path.name == "accounts.py" and "CheckConstraint" in line
                if ("func.lower" in line or bare_sql_lower) and not allowed:
                    offenders.append(f"{path.name}:{n}: {line.strip()}")
        assert offenders == []


class TestFR_A2:
    async def test_fr_a2_7_me_with_cookie_and_without(self, auth_client: AsyncClient) -> None:
        signup = await post(auth_client, SIGNUP, "maya@example.com")
        response = await me(auth_client, token_of(signup))
        assert response.status_code == 200
        body = response.json()
        assert uuid.UUID(body["id"])
        assert body["email"] == "maya@example.com"
        assert len(body["memberships"]) == 1
        membership = body["memberships"][0]
        assert uuid.UUID(membership["workspace_id"])
        assert membership["workspace_name"] == "My workspace"
        assert membership["role"] == "owner"
        assert body == signup.json()
        for bad in (await me(auth_client), await me(auth_client, "bogus")):
            assert bad.status_code == 401
            assert error_of(bad)["code"] == "unauthenticated"
            assert error_of(bad)["message"] == "Sign in to continue."

    async def test_fr_a2_8_login_creates_second_session(
        self, auth_client: AsyncClient, db_session: AsyncSession
    ) -> None:
        first = await post(auth_client, SIGNUP, "maya@example.com")
        response = await post(auth_client, LOGIN, "maya@example.com")
        assert response.status_code == 200
        assert response.json() == first.json()
        cookie = set_cookie(response).lower()
        for flag in COOKIE_FLAGS:
            assert flag in cookie
        assert token_of(response) != token_of(first)
        assert await scalar(db_session, "SELECT count(*) FROM sessions") == 2
        assert (await me(auth_client, token_of(response))).status_code == 200

    async def test_fr_a2_9_wrong_password_unknown_email_and_null_hash(
        self, auth_client: AsyncClient, user: Any
    ) -> None:
        await post(auth_client, SIGNUP, "other@example.com")
        attempts = [
            await post(auth_client, LOGIN, "other@example.com", WRONG),
            await post(auth_client, LOGIN, "nobody@example.com", PASSWORD),
            await post(auth_client, LOGIN, user.email, PASSWORD),
        ]
        for response in attempts:
            assert response.status_code == 401
            error = error_of(response)
            assert error["code"] == "invalid_credentials"
            assert error["message"] == BAD_CREDENTIALS
            assert "set-cookie" not in response.headers

    async def test_fr_a2_10_logout_revokes_session(
        self, auth_client: AsyncClient, db_session: AsyncSession
    ) -> None:
        token = token_of(await post(auth_client, SIGNUP, "maya@example.com"))
        response = await logout(auth_client, token)
        assert response.status_code == 204
        assert "max-age=0" in set_cookie(response).lower()
        assert await scalar(db_session, "SELECT revoked_at FROM sessions") is not None
        assert (await me(auth_client, token)).status_code == 401
        again = await logout(auth_client)
        assert again.status_code == 401
        assert error_of(again)["code"] == "unauthenticated"

    async def test_fr_a2_11_expired_session_is_401(
        self, auth_client: AsyncClient, db_session: AsyncSession
    ) -> None:
        token = token_of(await post(auth_client, SIGNUP, "maya@example.com"))
        assert (await me(auth_client, token)).status_code == 200
        await db_session.execute(text("UPDATE sessions SET expires_at = now() - interval '1 hour'"))
        await db_session.commit()
        response = await me(auth_client, token)
        assert response.status_code == 401
        assert error_of(response)["code"] == "unauthenticated"

    async def test_fr_a2_12_fifth_failure_returns_429(self, auth_client: AsyncClient) -> None:
        await post(auth_client, SIGNUP, "maya@example.com")
        for _ in range(4):
            assert (await post(auth_client, LOGIN, "maya@example.com", WRONG)).status_code == 401
        fifth = await post(auth_client, LOGIN, "maya@example.com", WRONG)
        assert fifth.status_code == 429
        assert error_of(fifth)["code"] == "rate_limited"
        assert error_of(fifth)["message"] == TOO_MANY
        assert 1 <= int(fifth.headers["Retry-After"]) <= 900

    async def test_fr_a2_12_sixth_attempt_with_correct_password_is_429(
        self, auth_client: AsyncClient
    ) -> None:
        await post(auth_client, SIGNUP, "maya@example.com")
        for _ in range(5):
            await post(auth_client, LOGIN, "maya@example.com", WRONG)
        sixth = await post(auth_client, LOGIN, "maya@example.com", PASSWORD)
        assert sixth.status_code == 429
        assert error_of(sixth)["code"] == "rate_limited"
        assert "set-cookie" not in sixth.headers

    async def test_fr_a2_12_window_expiry_allows_login(
        self, auth_client: AsyncClient, db_session: AsyncSession
    ) -> None:
        await post(auth_client, SIGNUP, "maya@example.com")
        for _ in range(5):
            await post(auth_client, LOGIN, "maya@example.com", WRONG)
        await db_session.execute(
            text(
                "UPDATE rate_limits SET window_start = window_start - interval '16 minutes'"
                " WHERE key = :k"
            ),
            {"k": "login:maya@example.com"},
        )
        await db_session.commit()
        assert (await post(auth_client, LOGIN, "maya@example.com")).status_code == 200

    async def test_fr_a2_13_success_resets_the_count(self, auth_client: AsyncClient) -> None:
        await post(auth_client, SIGNUP, "maya@example.com")
        for _ in range(4):
            assert (await post(auth_client, LOGIN, "maya@example.com", WRONG)).status_code == 401
        assert (await post(auth_client, LOGIN, "maya@example.com")).status_code == 200
        for _ in range(4):
            assert (await post(auth_client, LOGIN, "maya@example.com", WRONG)).status_code == 401

    async def test_fr_a2_13_limit_is_per_email(self, auth_client: AsyncClient) -> None:
        await post(auth_client, SIGNUP, "a@example.com")
        await post(auth_client, SIGNUP, "b@example.com")
        for _ in range(5):
            await post(auth_client, LOGIN, "a@example.com", WRONG)
        assert (await post(auth_client, LOGIN, "a@example.com")).status_code == 429
        assert (await post(auth_client, LOGIN, "b@example.com")).status_code == 200

    async def test_fr_a2_16_logs_events_and_no_secrets(
        self, capsys: pytest.CaptureFixture[str], auth_client: AsyncClient
    ) -> None:
        token = token_of(await post(auth_client, SIGNUP, "maya@example.com"))
        await post(auth_client, LOGIN, "maya@example.com", WRONG)
        await post(auth_client, LOGIN, "maya@example.com")
        await logout(auth_client, token)
        out = capsys.readouterr().out
        events: dict[str, dict[str, Any]] = {}
        for raw in out.splitlines():
            try:
                parsed = json.loads(raw)
            except ValueError:
                continue
            if isinstance(parsed, dict) and "event" in parsed:
                events[parsed["event"]] = parsed
        assert {"signup_succeeded", "login_failed", "login_succeeded"} <= events.keys()
        assert "maya@example.com" not in json.dumps(events["login_failed"])
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        for secret in (PASSWORD, WRONG, "$argon2id$", token, token_hash):
            assert secret not in out

    async def test_fr_a2_17_openapi_lists_auth_routes(self, auth_client: AsyncClient) -> None:
        paths = (await auth_client.get("/openapi.json")).json()["paths"]
        assert "post" in paths[SIGNUP]
        assert "post" in paths[LOGIN]
        assert "post" in paths[LOGOUT]
        assert "get" in paths[ME]

    def test_fr_a2_19_claude_md_documents_auth(self) -> None:
        doc = (API_ROOT.parent.parent / "CLAUDE.md").read_text(encoding="utf-8")
        for needle in (
            "app/core/security.py",
            "app/db/session.py",
            "app/api/deps.py",
            "auth_client",
        ):
            assert needle in doc


class TestNFR_S7:
    async def test_nfr_s7_14_per_ip_limit_on_auth_routes(
        self, auth_client: AsyncClient, db_session: AsyncSession
    ) -> None:
        for i in range(20):
            email = f"user{i}@example.com"
            if i % 2 == 0:
                assert (await post(auth_client, SIGNUP, email)).status_code == 201, i
            else:
                assert (await post(auth_client, LOGIN, email)).status_code == 401, i
        over = await post(auth_client, SIGNUP, "user99@example.com")
        assert over.status_code == 429
        assert error_of(over)["code"] == "rate_limited"
        assert error_of(over)["message"] == TOO_MANY
        assert 1 <= int(over.headers["Retry-After"]) <= 60
        rows = (await db_session.execute(text("SELECT key, count FROM rate_limits"))).all()
        ip_rows = [r for r in rows if r[0].startswith("auth_ip:")]
        assert [r[0] for r in ip_rows] == ["auth_ip:127.0.0.1"]
        assert ip_rows[0][1] == 21
