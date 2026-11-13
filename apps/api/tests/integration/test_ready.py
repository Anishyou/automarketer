import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from moto import mock_aws

from app.services import jobs
from tests.conftest import Committed
from tests.helpers import add_job, client_for, make_app, sql


class TestNFR_O4:
    async def test_nfr_o4_7_ready_ok_with_database(
        self, migrated_database_url: str, tmp_path: Path
    ) -> None:
        app = make_app(database_url=migrated_database_url, storage_local_root=tmp_path)
        async with client_for(app) as c:
            response = await c.get("/ready")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["checks"] == {"database": "ok", "storage": "ok", "queue": "ok"}
        assert isinstance(body["queue_oldest_age_seconds"], int)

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
        assert error["details"] == {
            "checks": {"database": "fail", "storage": "ok", "queue": "fail"},
            "queue_oldest_age_seconds": None,
        }
        assert "127.0.0.1" not in response.text

    async def test_nfr_o4_16_ready_503_when_s3_bucket_is_missing(
        self, migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
        monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
        with mock_aws():
            app = make_app(
                database_url=migrated_database_url,
                storage_backend="s3",
                s3_bucket="secret-bucket-name",
            )
            async with client_for(app) as c:
                response = await c.get("/ready")
        assert response.status_code == 503
        error = response.json()["error"]
        assert error["code"] == "not_ready"
        assert error["details"]["checks"] == {"database": "ok", "storage": "fail", "queue": "ok"}
        assert "secret-bucket-name" not in response.text

    async def test_nfr_o4_16_ready_does_not_leak_the_s3_endpoint(
        self, migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
        app = make_app(
            database_url=migrated_database_url,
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

    async def test_nfr_o4_17_ready_reports_oldest_queued_age(
        self, committed: Committed, migrated_database_url: str, tmp_path: Path
    ) -> None:
        ws = committed.workspace_id
        now = datetime.now(UTC)
        due = await add_job(committed.engine, ws, run_after=now - timedelta(minutes=20))
        later = await add_job(committed.engine, ws, run_after=now + timedelta(hours=1))
        app = make_app(database_url=migrated_database_url, storage_local_root=tmp_path)
        async with client_for(app) as c:
            response = await c.get("/ready")
            assert response.status_code == 200
            age = response.json()["queue_oldest_age_seconds"]
            assert isinstance(age, int)
            assert 1200 <= age <= 1299
            assert str(due) not in response.text
            assert str(later) not in response.text
            await sql(committed.engine, "DELETE FROM jobs WHERE workspace_id = :w", w=ws)
            response = await c.get("/ready")
        assert response.status_code == 200
        assert response.json()["queue_oldest_age_seconds"] == 0

    async def test_nfr_o4_18_ready_503_when_jobs_query_fails(
        self,
        migrated_database_url: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        async def boom(*args: object, **kwargs: object) -> float:
            raise RuntimeError("jobs-query-secret-text")

        monkeypatch.setattr(jobs, "oldest_queued_age_seconds", boom)
        app = make_app(database_url=migrated_database_url, storage_local_root=tmp_path)
        async with client_for(app) as c:
            response = await c.get("/ready")
        assert response.status_code == 503
        error = response.json()["error"]
        assert error["code"] == "not_ready"
        assert error["details"]["checks"] == {"database": "ok", "storage": "ok", "queue": "fail"}
        assert "jobs-query-secret-text" not in response.text
