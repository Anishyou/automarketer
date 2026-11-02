from tests.helpers import client_for, make_app

ALLOWED = "http://localhost:5111"
HSTS = "max-age=63072000; includeSubDomains"


class TestNFR_S4:
    async def test_nfr_s4_17_cors_allow_list(self) -> None:
        async with client_for(make_app()) as c:
            ok = await c.options(
                "/health",
                headers={"Origin": ALLOWED, "Access-Control-Request-Method": "GET"},
            )
            evil = await c.options(
                "/health",
                headers={
                    "Origin": "https://evil.example",
                    "Access-Control-Request-Method": "GET",
                },
            )
            simple = await c.get("/health", headers={"Origin": ALLOWED})
        assert ok.headers["Access-Control-Allow-Origin"] == ALLOWED
        assert ok.headers["Access-Control-Allow-Credentials"] == "true"
        assert "Access-Control-Allow-Origin" not in evil.headers
        assert "x-request-id" in simple.headers["Access-Control-Expose-Headers"].lower()

    async def test_nfr_s4_18_security_headers_on_every_response(self) -> None:
        app = make_app()

        async def boom() -> None:
            raise RuntimeError("boom")

        app.add_api_route("/t/boom", boom)
        async with client_for(app, raise_app_exceptions=False) as c:
            responses = [
                await c.get("/health"),
                await c.get("/does-not-exist"),
                await c.get("/t/boom"),
            ]
        assert [r.status_code for r in responses] == [200, 404, 500]
        for r in responses:
            assert r.headers["Strict-Transport-Security"] == HSTS
            assert r.headers["X-Content-Type-Options"] == "nosniff"
            assert r.headers["X-Frame-Options"] == "DENY"


class TestNFR_S7:
    async def test_nfr_s7_15_cors_exposes_retry_after_and_request_id(self) -> None:
        async with client_for(make_app()) as c:
            simple = await c.get("/health", headers={"Origin": ALLOWED})
        exposed = simple.headers["Access-Control-Expose-Headers"].lower()
        assert "retry-after" in exposed
        assert "x-request-id" in exposed
