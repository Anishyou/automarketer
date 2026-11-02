import time
import uuid
from typing import Any

import pytest
from sqlalchemy import delete, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tests.helpers import accounts


async def _count_memberships(db: AsyncSession, workspace_id: uuid.UUID) -> int:
    result = await db.execute(
        text("SELECT count(*) FROM memberships WHERE workspace_id = :w"), {"w": workspace_id}
    )
    return int(result.scalar_one())


class TestDomainModel_S4:
    async def test_s4_1_uuid7_id_and_timestamps(self, db_session: AsyncSession) -> None:
        ws = accounts().Workspace(name="Nori Kitchen")
        db_session.add(ws)
        await db_session.flush()
        await db_session.refresh(ws)
        assert isinstance(ws.id, uuid.UUID)
        assert ws.id.version == 7
        embedded_ms = ws.id.int >> 80
        assert abs(embedded_ms - time.time() * 1000) < 5000
        assert ws.created_at is not None and ws.created_at.tzinfo is not None
        assert ws.updated_at is not None and ws.updated_at.tzinfo is not None

    async def test_s4_2_updated_at_moves_on_update(self, db_session: AsyncSession) -> None:
        ws = accounts().Workspace(name="Nori Kitchen")
        db_session.add(ws)
        await db_session.flush()
        await db_session.refresh(ws)
        created, updated = ws.created_at, ws.updated_at
        ws.name = "Nori Kitchen 2"
        await db_session.flush()
        await db_session.refresh(ws)
        assert ws.updated_at > updated
        assert ws.created_at == created

    async def test_s4_3_membership_requires_workspace_id(
        self, db_session: AsyncSession, user: Any
    ) -> None:
        mod = accounts()
        db_session.add(mod.Membership(user_id=user.id, role=mod.Role.viewer))
        with pytest.raises(IntegrityError):
            await db_session.flush()

    async def test_s4_4_membership_unique_per_workspace_and_user(
        self, db_session: AsyncSession, workspace: Any, user: Any
    ) -> None:
        mod = accounts()
        db_session.add(
            mod.Membership(workspace_id=workspace.id, user_id=user.id, role=mod.Role.viewer)
        )
        with pytest.raises(IntegrityError):
            await db_session.flush()

    async def test_s4_5_role_check_constraint_in_database(
        self, db_session: AsyncSession, workspace: Any
    ) -> None:
        mod = accounts()
        good, bad = mod.User(email="a@example.com"), mod.User(email="b@example.com")
        db_session.add_all([good, bad])
        await db_session.flush()
        sql = text(
            "INSERT INTO memberships (id, workspace_id, user_id, role)"
            " VALUES (gen_random_uuid(), :w, :u, :r)"
        )
        # Control: the same raw insert with a valid role works.
        await db_session.execute(sql, {"w": workspace.id, "u": good.id, "r": "viewer"})
        with pytest.raises(IntegrityError) as exc:
            await db_session.execute(sql, {"w": workspace.id, "u": bad.id, "r": "superuser"})
        assert "check constraint" in str(exc.value.orig)

    async def test_s4_6_user_email_unique(self, db_session: AsyncSession, user: Any) -> None:
        db_session.add(accounts().User(email=user.email))
        with pytest.raises(IntegrityError):
            await db_session.flush()

    async def test_s4_6_user_email_must_be_lowercase(self, db_session: AsyncSession) -> None:
        db_session.add(accounts().User(email="Maya@Example.com"))
        with pytest.raises(IntegrityError) as exc:
            await db_session.flush()
        assert "check constraint" in str(exc.value.orig)

    async def test_s4_7_workspace_delete_cascades_to_memberships(
        self, db_session: AsyncSession, workspace: Any, user: Any
    ) -> None:
        mod = accounts()
        assert await _count_memberships(db_session, workspace.id) == 1
        await db_session.execute(delete(mod.Workspace).where(mod.Workspace.id == workspace.id))
        assert await _count_memberships(db_session, workspace.id) == 0
