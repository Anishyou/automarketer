"""NFR-P1: an index serves every read the app makes often. The routes run on an agency's workspace
next to 300 others, and each SELECT they send is explained and run again without the plans
that read whole tables: one that still reads a whole table, or much of one, has no index to use."""

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.db.session import get_db
from tests.bench.data import BRAND, WORKSPACE, Size, fill, token
from tests.helpers import make_app

SIZE = Size(brands=10, posts=400, others=300)  # 19,000 posts, 400 of them the brand's
BIG = {
    "assets",
    "audit_events",
    "calendar_slots",
    "jobs",
    "metric_snapshots",
    "post_variants",
    "posts",
    "publish_attempts",
    "review_events",
}

# The route and the most rows one of its queries may read from a table.
ROUTES = [
    ("/v1/workspaces/{w}/review-queue", 500),
    ("/v1/workspaces/{w}/brands", 500),
    ("/v1/workspaces/{w}/audit", 200),
    ("/v1/workspaces/{w}/usage", 200),
    ("/v1/brands/{b}/posts", 500),
    ("/v1/brands/{b}/posts?status=published&limit=1", 500),
    ("/v1/brands/{b}/posts?status=failed", 500),
    ("/v1/brands/{b}/assets", 500),
    ("/v1/brands/{b}/calendar", 200),
    ("/v1/brands/{b}/analytics/overview", 500),
    ("/v1/brands/{b}/analytics/breakdown", 500),
    ("/v1/brands/{b}/analytics/top-posts", 500),
    ("/v1/posts/{p}", 50),
    ("/v1/posts/{p}/attempts", 50),
    ("/v1/posts/{p}/metrics", 50),
]


@pytest.fixture
async def api(db_session: AsyncSession, tmp_path: Path) -> AsyncIterator[AsyncClient]:
    await fill(await db_session.connection(), SIZE)
    app = make_app(storage_local_root=tmp_path)

    async def override() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_db] = override
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="https://test",
        headers={"Cookie": f"am_session={token(0)}"},
    ) as client:
        yield client


def scans(node: dict[str, Any]) -> list[tuple[str, str, int]]:
    """(node type, table, rows read) of every scan of a big table under `node`."""
    found = [s for child in node.get("Plans", []) for s in scans(child)]
    if node.get("Relation Name") in BIG:
        kept = node["Actual Rows"] + node.get("Rows Removed by Filter", 0)
        found.append((node["Node Type"], node["Relation Name"], kept * node["Actual Loops"]))
    return found


async def planner(conn: AsyncConnection, whole_tables: str) -> None:
    """Whether a plan may read a whole table for a scan or a join, which is often cheapest here."""
    for way in ("seqscan", "hashjoin", "mergejoin"):
        await conn.execute(text(f"SET LOCAL enable_{way} = {whole_tables}"))


async def test_nfr_p1_an_index_serves_every_list_and_dashboard(
    api: AsyncClient, db_session: AsyncSession
) -> None:
    conn = await db_session.connection()
    post = await conn.scalar(
        text("SELECT id FROM posts WHERE brand_id = :b AND status = 'published' LIMIT 1"),
        {"b": BRAND},
    )
    assert isinstance(post, uuid.UUID)
    sent: list[tuple[str, Any]] = []

    def record(_c: Any, _cur: Any, statement: str, params: Any, _ctx: Any, _many: bool) -> None:
        if statement.startswith(("SELECT", "WITH")):
            sent.append((statement, params))

    wrong: list[str] = []
    for route, limit in ROUTES:
        sent.clear()
        event.listen(conn.sync_connection, "before_cursor_execute", record)
        try:
            r = await api.get(route.format(w=WORKSPACE, b=BRAND, p=post))
        finally:
            event.remove(conn.sync_connection, "before_cursor_execute", record)
        assert r.status_code == 200, (route, r.text)
        assert sent, route
        await planner(conn, "off")
        for statement, params in sent:
            plan = await conn.exec_driver_sql("EXPLAIN (ANALYZE, FORMAT JSON) " + statement, params)
            answer = plan.scalar_one()
            top = (json.loads(answer) if isinstance(answer, str) else answer)[0]["Plan"]
            for kind, table, rows in scans(top):
                if kind == "Seq Scan" or rows > limit:
                    wrong.append(f"{route}: {kind} of {table} read {rows:.0f} rows")
        await planner(conn, "on")
    assert not wrong, "\n".join(wrong)
