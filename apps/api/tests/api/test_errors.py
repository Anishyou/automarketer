from fastapi import FastAPI

from tests.helpers import app_error, client_for, make_app


def build_app() -> FastAPI:
    app = make_app()

    async def not_found() -> None:
        raise app_error("brand_not_found", 404, "Brand not found")

    async def needs_int(n: int) -> dict[str, int]:
        return {"n": n}

    async def boom() -> None:
        raise RuntimeError("db password is hunter2")

    app.add_api_route("/t/app-error", not_found)
    app.add_api_route("/t/int", needs_int)
    app.add_api_route("/t/boom", boom)
    return app


class TestNFR_R6:
    async def test_nfr_r6_13_app_error_envelope(self) -> None:
        async with client_for(build_app()) as c:
            response = await c.get("/t/app-error")
        assert response.status_code == 404
        assert response.json() == {
            "error": {
                "code": "brand_not_found",
                "message": "Brand not found",
                "details": {},
                "request_id": response.headers["X-Request-ID"],
            }
        }

    async def test_nfr_r6_14_validation_error_has_no_input(self) -> None:
        async with client_for(build_app()) as c:
            response = await c.get("/t/int?n=abc")
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "validation_error"
        first = error["details"]["errors"][0]
        assert {"loc", "msg", "type"} <= first.keys()
        assert "input" not in first
        assert "ctx" not in first

    async def test_nfr_r6_15_not_found_and_method_not_allowed(self) -> None:
        async with client_for(build_app()) as c:
            missing = await c.get("/does-not-exist")
            wrong_method = await c.post("/health")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"
        assert missing.json()["error"]["request_id"] == missing.headers["X-Request-ID"]
        assert wrong_method.status_code == 405
        assert wrong_method.json()["error"]["code"] == "method_not_allowed"
        assert "Allow" in wrong_method.headers

    async def test_nfr_r6_16_unhandled_error_is_opaque(self) -> None:
        async with client_for(build_app(), raise_app_exceptions=False) as c:
            response = await c.get("/t/boom")
        assert response.status_code == 500
        error = response.json()["error"]
        assert error["code"] == "internal_error"
        assert error["message"] == "Internal server error"
        assert error["details"] == {}
        assert "hunter2" not in response.text
        assert "Traceback" not in response.text
        assert response.headers["X-Request-ID"]


class TestNFR_S7:
    async def test_nfr_s7_15_app_error_headers_reach_response(self) -> None:
        app = make_app()

        async def limited() -> None:
            raise app_error("x", 429, "m", headers={"Retry-After": "7"})

        app.add_api_route("/t/limited", limited)
        async with client_for(app) as c:
            response = await c.get("/t/limited")
        assert response.status_code == 429
        assert response.headers["Retry-After"] == "7"
        error = response.json()["error"]
        assert error["code"] == "x"
        assert error["message"] == "m"
        assert error["request_id"] == response.headers["X-Request-ID"]
