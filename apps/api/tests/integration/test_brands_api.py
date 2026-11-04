from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.helpers import SignIn, as_

LONG_URL = "https://example.com/" + "a" * (2049 - len("https://example.com/"))


async def count(db: AsyncSession, table: str) -> int:
    return int((await db.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one())  # noqa: S608


class TestFR_B1:
    async def test_fr_b1_1_editor_post_returns_202_and_queues_a_crawl_job(
        self, auth_client: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        response = await auth_client.post(
            f"/v1/workspaces/{workspace.id}/brands",
            json={"url": "https://example.com/"},
            headers=as_(await sign_in("editor")),
        )
        assert response.status_code == 202
        body = response.json()
        assert set(body) == {"brand_id", "job_id"}
        brand = (
            await db_session.execute(
                text("SELECT workspace_id, website_url FROM brands WHERE id = :i"),
                {"i": body["brand_id"]},
            )
        ).one()
        assert brand.workspace_id == workspace.id
        assert brand.website_url == "https://example.com/"
        job = (
            await db_session.execute(
                text("SELECT * FROM jobs WHERE id = :i"), {"i": body["job_id"]}
            )
        ).one()
        assert job.type == "crawl"
        assert job.status == "queued"
        assert job.max_attempts == 1
        assert job.payload == {"brand_id": body["brand_id"]}
        assert job.workspace_id == workspace.id

    @pytest.mark.parametrize(
        "body",
        [
            {"url": "example.com"},
            {"url": "ftp://example.com"},
            {"url": "javascript:alert(1)"},
            {"url": LONG_URL},
            {"url": "https://example.com/" + "é" * 1000},
            {"url": "https://a.com?" + "q" * 2034},
            {},
        ],
        ids=[
            "no_scheme",
            "ftp",
            "javascript",
            "too_long",
            "long_after_encoding",
            "long_after_adding_slash",
            "empty",
        ],
    )
    async def test_fr_b1_2_invalid_body_gets_422_and_adds_no_rows(
        self,
        body: dict[str, Any],
        auth_client: AsyncClient,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
    ) -> None:
        assert len(LONG_URL) == 2049
        response = await auth_client.post(
            f"/v1/workspaces/{workspace.id}/brands",
            json=body,
            headers=as_(await sign_in("editor")),
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"
        assert await count(db_session, "brands") == 0
        assert await count(db_session, "jobs") == 0

    async def test_fr_b1_3_viewer_gets_403_and_no_brand(
        self, auth_client: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        response = await auth_client.post(
            f"/v1/workspaces/{workspace.id}/brands",
            json={"url": "https://example.com/"},
            headers=as_(await sign_in("viewer")),
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"
        assert await count(db_session, "brands") == 0

    async def test_fr_b1_3_non_member_gets_404(
        self, auth_client: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        response = await auth_client.post(
            f"/v1/workspaces/{workspace.id}/brands",
            json={"url": "https://example.com/"},
            headers=as_(await sign_in(None)),
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "workspace_not_found"
        assert await count(db_session, "brands") == 0
