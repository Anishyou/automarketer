from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from tests.helpers import accounts

_FIND = text("SELECT count(*) FROM workspaces WHERE id = :id")


class TestNFR_T3:
    async def test_nfr_t3_8_commit_inside_test_is_rolled_back(
        self, db_session: AsyncSession, migrated_database_url: str
    ) -> None:
        ws = accounts().Workspace(name="Committed?")
        db_session.add(ws)
        await db_session.commit()
        engine = create_async_engine(migrated_database_url, poolclass=NullPool)
        try:
            async with engine.connect() as other:
                assert (await other.execute(_FIND, {"id": ws.id})).scalar_one() == 0
        finally:
            await engine.dispose()
        assert (await db_session.execute(_FIND, {"id": ws.id})).scalar_one() == 1

    async def test_nfr_t3_9_user_fixture_is_workspace_owner(
        self, db_session: AsyncSession, workspace: Any, user: Any
    ) -> None:
        mod = accounts()
        result = await db_session.execute(
            select(mod.Membership).where(mod.Membership.user_id == user.id)
        )
        rows = result.scalars().all()
        assert len(rows) == 1
        assert rows[0].role == mod.Role.owner
        assert rows[0].workspace_id == workspace.id
