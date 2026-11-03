import time
from pathlib import Path

import pytest
from moto import mock_aws

from tests.helpers import client_for, make_app


class TestNFR_O4:
    async def test_nfr_o4_7_ready_ok_with_database(self, database_url: str, tmp_path: Path) -> None:
        app = make_app(database_url=database_url, storage_local_root=tmp_path)
        async with client_for(app) as c:
            response = await c.get("/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "checks": {"database": "ok", "storage": "ok"}}

    async def test_nfr_o4_8_ready_503_when_database_down(self, tmp_path: Path) -> None:
        app = make_app(
            database_url="postgresql+asyncpg://u:p@127.0.0.1:1/x", storage_local_root=tmp_path
        )
        start = time.monotonic()
        async with client_for(app) as c:
            response = await c.get("/ready")
        assert time.monotonic() - start < 5
        assert response.status_code == 503
        error = response.json()["error"]
        assert error["code"] == "not_ready"
        assert error["details"] == {"checks": {"database": "fail", "storage": "ok"}}
        assert "127.0.0.1" not in response.text

    async def test_nfr_o4_16_ready_503_when_s3_bucket_is_missing(
        self, database_url: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
        monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
        with mock_aws():
            app = make_app(
                database_url=database_url, storage_backend="s3", s3_bucket="secret-bucket-name"
            )
            async with client_for(app) as c:
                response = await c.get("/ready")
        assert response.status_code == 503
        error = response.json()["error"]
        assert error["code"] == "not_ready"
        assert error["details"]["checks"] == {"database": "ok", "storage": "fail"}
        assert "secret-bucket-name" not in response.text

    async def test_nfr_o4_16_ready_does_not_leak_the_s3_endpoint(
        self, database_url: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
        app = make_app(
            database_url=database_url,
            storage_backend="s3",
            s3_bucket="secret-bucket-name",
            s3_endpoint_url="http://s3-internal.example:9000",
        )
        start = time.monotonic()
        async with client_for(app) as c:
            response = await c.get("/ready")
        assert time.monotonic() - start < 5
        assert response.status_code == 503
        assert response.json()["error"]["details"]["checks"]["storage"] == "fail"
        assert "s3-internal.example" not in response.text
        assert "secret-bucket-name" not in response.text
