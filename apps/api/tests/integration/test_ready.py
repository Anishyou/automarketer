import time

from tests.helpers import client_for, make_app


class TestNFR_O4:
    async def test_nfr_o4_7_ready_ok_with_database(self, database_url: str) -> None:
        app = make_app(database_url=database_url)
        async with client_for(app) as c:
            response = await c.get("/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "checks": {"database": "ok"}}

    async def test_nfr_o4_8_ready_503_when_database_down(self) -> None:
        app = make_app(database_url="postgresql+asyncpg://u:p@127.0.0.1:1/x")
        start = time.monotonic()
        async with client_for(app) as c:
            response = await c.get("/ready")
        assert time.monotonic() - start < 5
        assert response.status_code == 503
        error = response.json()["error"]
        assert error["code"] == "not_ready"
        assert error["details"] == {"checks": {"database": "fail"}}
        assert "127.0.0.1" not in response.text
