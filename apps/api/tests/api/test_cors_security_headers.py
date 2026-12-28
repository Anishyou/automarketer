from tests.helpers import client_for, make_app

ALLOWED = "http://localhost:5111"
HSTS = "max-age=63072000; includeSubDomains"
CSP = "default-src 'none'; media-src 'self'; frame-ancestors 'none'"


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
            assert r.headers["Content-Security-Policy"] == CSP

    async def test_nfr_s4_docs_pages_keep_their_scripts_but_cannot_be_framed(self) -> None:
        async with client_for(make_app()) as c:
            for path in ("/docs", "/redoc"):
                r = await c.get(path)
                assert r.status_code == 200
                policy = r.headers["Content-Security-Policy"]
                assert "default-src" not in policy
                assert "frame-ancestors 'none'" in policy


class TestNFR_S7:
    async def test_nfr_s7_15_cors_exposes_retry_after_and_request_id(self) -> None:
        async with client_for(make_app()) as c:
            simple = await c.get("/health", headers={"Origin": ALLOWED})
        exposed = simple.headers["Access-Control-Expose-Headers"].lower()
        assert "retry-after" in exposed
        assert "x-request-id" in exposed


class TestFR_M1:
    async def test_fr_m1_preflight_allows_json_post_with_credentials(self) -> None:
        async with client_for(make_app()) as c:
            r = await c.options(
                "/v1/auth/login",
                headers={
                    "Origin": ALLOWED,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type",
                },
            )
        assert r.status_code == 200
        assert r.headers["Access-Control-Allow-Origin"] == ALLOWED
        assert r.headers["Access-Control-Allow-Credentials"] == "true"
        assert "POST" in r.headers["Access-Control-Allow-Methods"]
        assert "content-type" in r.headers["Access-Control-Allow-Headers"].lower()

    async def test_fr_m1_preflight_rejects_unknown_origin(self) -> None:
        async with client_for(make_app()) as c:
            r = await c.options(
                "/v1/auth/login",
                headers={
                    "Origin": "https://evil.example",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type",
                },
            )
        assert "Access-Control-Allow-Origin" not in r.headers
