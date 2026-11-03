from collections.abc import Iterator

import pytest
from fastapi import FastAPI, Request
from sqlalchemy import text

from app.core.settings import Settings
from tests.helpers import (
    SENTRY_TEST_DSN,
    CapturingTransport,
    app_error,
    client_for,
    make_app,
    reset_sentry,
    sentry_mod,
)

# Built at run time so the literals never sit in a source line the SDK could attach as context.
EMAIL = "a" + "@" + "b.com"
COOKIE = {"Cookie": "am_session=" + "secret" + "-token"}
BODY = {"note": "body" + "-secret"}
PARAM = "hash" + "-secret-param"  # a bind value, like a password hash


@pytest.fixture(autouse=True)
def clean_sentry() -> Iterator[None]:
    reset_sentry()
    yield
    reset_sentry()


async def boom() -> None:
    raise RuntimeError("boom " + EMAIL)


async def conflict() -> None:
    raise app_error("x", 409, "X")


async def needs_int(n: int) -> dict[str, int]:
    return {"n": n}


async def duplicate_row(request: Request) -> None:
    async with request.app.state.engine.connect() as conn:
        await conn.execute(text("CREATE TEMP TABLE dup (k text PRIMARY KEY, v text)"))
        for _ in range(2):  # the second insert raises IntegrityError
            await conn.execute(text("INSERT INTO dup VALUES ('k', :v)"), {"v": PARAM})


def build(**overrides: str) -> tuple[FastAPI, CapturingTransport]:
    app = make_app(sentry_dsn=SENTRY_TEST_DSN, **overrides)
    transport = CapturingTransport()
    settings = Settings(_env_file=None, sentry_dsn=SENTRY_TEST_DSN)
    sentry_mod().init_sentry(settings, "api", transport=transport)
    app.add_api_route("/t/boom", boom, methods=["POST"])
    app.add_api_route("/t/conflict", conflict)
    app.add_api_route("/t/int", needs_int)
    app.add_api_route("/t/duplicate", duplicate_row)
    return app, transport


class TestNFR_O5:
    async def test_nfr_o5_5_unhandled_error_is_reported_once_and_scrubbed(self) -> None:
        app, transport = build()
        async with client_for(app, raise_app_exceptions=False) as c:
            response = await c.post("/t/boom", headers=COOKIE, json=BODY)
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"
        request_id = response.headers["X-Request-ID"]
        assert len(transport.events) == 1
        event = transport.events[0]
        assert event["exception"]["values"][-1]["type"] == "RuntimeError"
        assert event["tags"]["request_id"] == request_id
        raw = transport.raw.decode("utf-8", errors="replace")
        for secret in (EMAIL, "secret-token", "body-secret"):
            assert secret not in raw, secret

    async def test_nfr_o5_5_each_failing_request_gets_its_own_request_id_tag(self) -> None:
        app, transport = build()
        async with client_for(app, raise_app_exceptions=False) as c:
            first = await c.post("/t/boom")
            second = await c.post("/t/boom")
        tags = [e["tags"]["request_id"] for e in transport.events]
        assert tags == [first.headers["X-Request-ID"], second.headers["X-Request-ID"]]

    async def test_nfr_o5_6_expected_errors_are_not_reported(self) -> None:
        app, transport = build()
        async with client_for(app, raise_app_exceptions=False) as c:
            statuses = [
                (await c.get("/t/conflict")).status_code,
                (await c.get("/nope")).status_code,
                (await c.get("/t/int")).status_code,
                (await c.post("/health")).status_code,
            ]
            assert statuses == [409, 404, 422, 405]
            assert transport.events == []
            # Control: the same transport does receive a real failure.
            assert (await c.post("/t/boom")).status_code == 500
        assert len(transport.events) == 1

    async def test_nfr_o5_5_sql_bind_parameters_never_reach_sentry_or_logs(
        self, database_url: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        app, transport = build(database_url=database_url)
        async with client_for(app, raise_app_exceptions=False) as c:
            assert (await c.get("/t/duplicate")).status_code == 500
        assert len(transport.events) == 1
        assert transport.events[0]["exception"]["values"][-1]["type"] == "IntegrityError"
        assert PARAM not in transport.raw.decode("utf-8", errors="replace")
        assert PARAM not in capsys.readouterr().out
