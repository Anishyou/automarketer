import importlib
import uuid
from typing import Any

import pytest
from httpx import AsyncClient, Response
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


async def new_brand(db: AsyncSession, workspace: Any) -> uuid.UUID:
    """A brand with a computed digest time, so a reset to NULL shows."""
    brand = importlib.import_module("app.domain.brands").Brand(
        workspace_id=workspace.id, website_url=None
    )
    db.add(brand)
    await db.flush()
    await db.execute(
        text("UPDATE brands SET digest_due_at = now() + interval '1 day' WHERE id = :i"),
        {"i": brand.id},
    )
    brand_id: uuid.UUID = brand.id
    return brand_id


async def digest_row(db: AsyncSession, brand_id: uuid.UUID) -> Any:
    return (
        await db.execute(
            text("SELECT digest, quiet_start, quiet_end, digest_due_at FROM brands WHERE id = :i"),
            {"i": brand_id},
        )
    ).one()


class TestFR_G6_BrandSettings:
    async def patch(self, c: AsyncClient, brand_id: uuid.UUID, token: str, body: Any) -> Response:
        return await c.patch(f"/v1/brands/{brand_id}", json=body, headers=as_(token))

    async def test_fr_g6_13_digest_and_quiet_hours_are_set_and_reset_the_due_time(
        self, auth_client: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        token = await sign_in("editor")
        brand_id = await new_brand(db_session, workspace)
        r = await self.patch(
            auth_client,
            brand_id,
            token,
            {"digest": "weekly", "quiet_hours": {"start": "22:00", "end": "07:00"}},
        )
        assert r.status_code == 200, r.text
        assert r.json()["digest"] == "weekly"
        assert r.json()["quiet_hours"] == {"start": "22:00", "end": "07:00"}
        row = await digest_row(db_session, brand_id)
        assert (row.digest, str(row.quiet_start), str(row.quiet_end)) == (
            "weekly",
            "22:00:00",
            "07:00:00",
        )
        assert row.digest_due_at is None

        await db_session.execute(
            text("UPDATE brands SET digest_due_at = now() WHERE id = :i"), {"i": brand_id}
        )
        r = await self.patch(auth_client, brand_id, token, {"quiet_hours": None})
        assert r.status_code == 200, r.text
        assert r.json()["quiet_hours"] is None
        assert r.json()["digest"] == "weekly"
        row = await digest_row(db_session, brand_id)
        assert (row.quiet_start, row.quiet_end, row.digest_due_at) == (None, None, None)

        await db_session.execute(
            text("UPDATE brands SET digest_due_at = now() WHERE id = :i"), {"i": brand_id}
        )
        r = await self.patch(auth_client, brand_id, token, {"timezone": "Europe/London"})
        assert r.status_code == 200, r.text
        assert (await digest_row(db_session, brand_id)).digest_due_at is None

    async def test_fr_e4_brand_bar_is_off_by_default_and_set_by_patch(
        self, auth_client: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        token = await sign_in("editor")
        brand_id = await new_brand(db_session, workspace)
        r = await self.patch(auth_client, brand_id, token, {})
        assert r.status_code == 200, r.text
        assert r.json()["brand_bar"] is False
        r = await self.patch(auth_client, brand_id, token, {"brand_bar": True})
        assert r.status_code == 200, r.text
        assert r.json()["brand_bar"] is True
        assert (r.json()["digest"], r.json()["timezone"]) == ("daily", "UTC")
        bar = await db_session.scalar(
            text("SELECT brand_bar FROM brands WHERE id = :i"), {"i": brand_id}
        )
        assert bar is True
        r = await self.patch(auth_client, brand_id, token, {"digest": "off"})
        assert r.json()["brand_bar"] is True  # untouched when not sent
        r = await self.patch(auth_client, brand_id, token, {"brand_bar": False})
        assert r.status_code == 200, r.text
        assert r.json()["brand_bar"] is False

    @pytest.mark.parametrize(
        "body", [{"brand_bar": None}, {"brand_bar": "yes"}], ids=["null", "text"]
    )
    async def test_fr_e4_bad_brand_bar_is_422(
        self,
        body: dict[str, Any],
        auth_client: AsyncClient,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
    ) -> None:
        brand_id = await new_brand(db_session, workspace)
        r = await self.patch(auth_client, brand_id, await sign_in("editor"), body)
        assert r.status_code == 422, r.text
        assert r.json()["error"]["code"] == "validation_error"
        bar = await db_session.scalar(
            text("SELECT brand_bar FROM brands WHERE id = :i"), {"i": brand_id}
        )
        assert bar is False

    @pytest.mark.parametrize(("role", "status"), [("viewer", 403), (None, 404)])
    async def test_fr_e4_viewer_and_non_member_cannot_set_brand_bar(
        self,
        role: str | None,
        status: int,
        auth_client: AsyncClient,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
    ) -> None:
        brand_id = await new_brand(db_session, workspace)
        r = await self.patch(auth_client, brand_id, await sign_in(role), {"brand_bar": True})
        assert r.status_code == status, r.text
        bar = await db_session.scalar(
            text("SELECT brand_bar FROM brands WHERE id = :i"), {"i": brand_id}
        )
        assert bar is False

    async def test_fr_g6_13_new_brands_default_to_a_daily_digest(
        self, auth_client: AsyncClient, db_session: AsyncSession, workspace: Any, sign_in: SignIn
    ) -> None:
        brand_id = await new_brand(db_session, workspace)
        r = await self.patch(auth_client, brand_id, await sign_in("editor"), {})
        assert r.status_code == 200, r.text
        assert (r.json()["digest"], r.json()["quiet_hours"]) == ("daily", None)

    @pytest.mark.parametrize(
        "body",
        [
            {"digest": None},
            {"digest": "hourly"},
            {"quiet_hours": {"start": "7:00", "end": "08:00"}},
            {"quiet_hours": {"start": "07:00", "end": "24:00"}},
            {"quiet_hours": {"start": "22:00", "end": "22:00"}},
            {"quiet_hours": {"start": "22:00"}},
            {"quiet_hours": {"start": "22:00", "end": "07:00", "days": 2}},
        ],
        ids=["null", "hourly", "one_digit_hour", "hour_24", "equal", "no_end", "extra_key"],
    )
    async def test_fr_g6_13_bad_digest_settings_are_422(
        self,
        body: dict[str, Any],
        auth_client: AsyncClient,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
    ) -> None:
        brand_id = await new_brand(db_session, workspace)
        before = await digest_row(db_session, brand_id)
        r = await self.patch(auth_client, brand_id, await sign_in("editor"), body)
        assert r.status_code == 422, r.text
        assert r.json()["error"]["code"] == "validation_error"
        assert await digest_row(db_session, brand_id) == before

    async def test_fr_g6_13_brand_deleted_before_the_lock_is_404(
        self,
        auth_client: AsyncClient,
        db_session: AsyncSession,
        workspace: Any,
        sign_in: SignIn,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from sqlalchemy.sql import Select
        from sqlalchemy.sql.util import find_tables

        token = await sign_in("editor")
        brand_id = await new_brand(db_session, workspace)
        fired: list[bool] = []
        execute = AsyncSession.execute

        def wrap(name: str) -> None:
            original = getattr(AsyncSession, name)

            async def wrapper(self: Any, statement: Any, *a: Any, **kw: Any) -> Any:
                # The row goes between authorize and update_settings' FOR UPDATE.
                if (
                    not fired
                    and isinstance(statement, Select)
                    and statement._for_update_arg is not None
                    and any(t.name == "brands" for t in find_tables(statement, include_joins=True))
                ):
                    fired.append(True)
                    await execute(self, text("DELETE FROM brands WHERE id = :i"), {"i": brand_id})
                return await original(self, statement, *a, **kw)

            monkeypatch.setattr(AsyncSession, name, wrapper)

        for name in ("execute", "scalar", "scalars"):
            wrap(name)
        r = await self.patch(auth_client, brand_id, token, {"digest": "off"})
        assert fired == [True]
        assert r.status_code == 404, r.text
        assert r.json()["error"]["code"] == "brand_not_found"
