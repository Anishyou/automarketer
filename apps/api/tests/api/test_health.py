from httpx import AsyncClient

from tests.helpers import client_for, make_app


class TestNFR_O4:
    async def test_nfr_o4_6_health_ok_without_database(self, client: AsyncClient) -> None:
        response = await client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

    async def test_nfr_o4_6_health_on_factory_app(self) -> None:
        app = make_app(database_url="postgresql+asyncpg://u:p@127.0.0.1:1/x")
        async with client_for(app) as c:
            response = await c.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
