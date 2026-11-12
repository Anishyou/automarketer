"""The demo seed (NFR-D2): `python -m app.seed` builds a working Nori Kitchen workspace on the fake
providers, step by step and idempotently. The demo credentials are read from `app.seed`, never
written here."""

import asyncio
import importlib
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.settings import Settings
from app.providers.text.fake import FakeTextProvider
from tests.helpers import client_for, make_app
from tests.integration.test_brand_profile import profile
from tests.integration.test_calendar import strategy_body

API_ROOT = Path(__file__).resolve().parents[2]
FAKE = Settings(_env_file=None, providers="fake")


def seed_mod() -> Any:
    return importlib.import_module("app.seed")


def app_error_cls() -> Any:
    return importlib.import_module("app.core.errors").AppError


@pytest.fixture
def pinned(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> datetime:
    """A fixed clock for calendar.now() and local storage for the seeded images."""
    when = datetime.now(UTC).replace(hour=23, minute=30, second=0, microsecond=0)
    calendar = importlib.import_module("app.services.strategy.calendar")
    monkeypatch.setattr(calendar, "now", lambda: when)
    storage = importlib.import_module("app.providers.storage.local").LocalDiskStorage(
        tmp_path / "seeded", signing_key=b"k" * 32
    )
    monkeypatch.setattr(seed_mod(), "build_storage", lambda settings: storage)
    return when


async def rows(engine: AsyncEngine, statement: str, **params: Any) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        return [dict(r._mapping) for r in await conn.execute(text(statement), params)]


async def count(engine: AsyncEngine, statement: str, **params: Any) -> int:
    return int((await rows(engine, statement, **params))[0]["n"])


async def table_counts(engine: AsyncEngine) -> dict[str, int]:
    names = [
        r["tablename"]
        for r in await rows(engine, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    ]
    return {
        name: await count(engine, f'SELECT count(*) AS n FROM "{name}"')  # noqa: S608
        for name in names
    }


async def jobs_of(engine: AsyncEngine, type_: str) -> list[dict[str, Any]]:
    return await rows(engine, "SELECT * FROM jobs WHERE type = :t", t=type_)


class TestNFR_D2:
    async def test_nfr_d2_19_a_fresh_seed_builds_a_working_demo(
        self, scratch_engine: AsyncEngine, pinned: datetime
    ) -> None:
        m = seed_mod()
        first = await m.seed(scratch_engine, FAKE)
        engine = scratch_engine

        (user,) = await rows(engine, "SELECT * FROM users")
        assert user["email"] == m.DEMO_EMAIL
        assert user["id"] == first.user_id
        assert user["password_hash"].startswith("$argon2")
        (ws,) = await rows(engine, "SELECT * FROM workspaces")
        assert (ws["id"], ws["name"]) == (first.workspace_id, m.DEMO_WORKSPACE)
        assert m.DEMO_WORKSPACE == "Demo workspace"
        (member,) = await rows(engine, "SELECT * FROM memberships")
        assert (member["user_id"], member["workspace_id"], member["role"]) == (
            first.user_id,
            first.workspace_id,
            "owner",
        )
        (brand,) = await rows(engine, "SELECT * FROM brands")
        assert brand["id"] == first.brand_id
        assert brand["website_url"] is None
        (version,) = await rows(engine, "SELECT * FROM brand_profile_versions")
        assert version["version"] == 1
        fields = version["fields"]
        assert fields["name"]["value"] == "Nori Kitchen"
        assert fields["industry"]["value"]["vertical"] == "restaurant"

        (strategy,) = await rows(engine, "SELECT * FROM strategies")
        assert strategy["saved_at"] is not None
        assert strategy["autopilot"] is False
        assert 4 <= len(strategy["fields"]["pillars"]) <= 6

        calendar = importlib.import_module("app.services.strategy.calendar")
        tz = calendar.zone(brand["timezone"])
        tomorrow = pinned.astimezone(tz).date() + timedelta(days=1)
        slots = await rows(engine, "SELECT starts_at FROM calendar_slots")
        assert slots
        days: list[date] = [s["starts_at"].astimezone(tz).date() for s in slots]
        assert all(tomorrow <= d < tomorrow + timedelta(days=28) for d in days)

        posts = await rows(engine, "SELECT * FROM posts")
        assert len(posts) == 3
        assert {p["status"] for p in posts} == {"needs_review"}
        for post in posts:
            (variant,) = await rows(
                engine, "SELECT * FROM post_variants WHERE post_id = :p", p=post["id"]
            )
            assert variant["asset_id"] is not None
            assert [f for f in variant["review_flags"] if f["level"] == "block"] == []

        every = await rows(engine, "SELECT type, status, max_attempts FROM jobs")
        assert {j["status"] for j in every} == {"succeeded"}
        assert {j["max_attempts"] for j in every} == {1}
        types = [j["type"] for j in every]
        assert types.count("manual_profile") == 1
        assert types.count("calendar_generation") == 1
        assert types.count("post_generation") == 3

        before, jobs_before = await table_counts(engine), len(every)
        second = await m.seed(scratch_engine, FAKE)
        assert second == first
        assert await table_counts(engine) == before
        assert await count(engine, "SELECT count(*) AS n FROM jobs") == jobs_before

        await self.login_and_approve(engine, m, posts[0]["id"])

    async def login_and_approve(self, engine: AsyncEngine, m: Any, post_id: Any) -> None:
        app = make_app()

        async def override() -> AsyncIterator[AsyncSession]:
            async with AsyncSession(engine, expire_on_commit=False) as s:
                yield s

        app.dependency_overrides[importlib.import_module("app.db.session").get_db] = override
        async with client_for(app) as client:
            client.base_url = httpx.URL("https://test")
            r = await client.post(
                "/v1/auth/login", json={"email": m.DEMO_EMAIL, "password": m.DEMO_PASSWORD}
            )
            assert r.status_code == 200, r.text
            r = await client.post(f"/v1/posts/{post_id}/approve", json={"base_version": 1})
            assert r.status_code == 200, r.text

    async def test_nfr_d2_20_an_existing_user_is_reused_and_never_modified(
        self, scratch_engine: AsyncEngine, pinned: datetime
    ) -> None:
        m = seed_mod()
        security = importlib.import_module("app.core.security")
        accounts = importlib.import_module("app.domain.accounts")
        old_hash = security.hash_password("a different password")
        async with AsyncSession(scratch_engine, expire_on_commit=False) as s:
            existing = accounts.User(email=m.DEMO_EMAIL, password_hash=old_hash)
            s.add(existing)
            await s.commit()

        seeded = await m.seed(scratch_engine, FAKE)

        (user,) = await rows(scratch_engine, "SELECT id, password_hash FROM users")
        assert (user["id"], user["password_hash"]) == (existing.id, old_hash)
        assert seeded.user_id == existing.id
        assert await count(scratch_engine, "SELECT count(*) AS n FROM posts") == 3

    async def test_nfr_d2_20_four_pillars_already_there_means_no_pillars_job(
        self, scratch_engine: AsyncEngine, pinned: datetime
    ) -> None:
        m = seed_mod()
        accounts = importlib.import_module("app.domain.accounts")
        brands = importlib.import_module("app.domain.brands")
        strategy = importlib.import_module("app.domain.strategy")
        body, stand_in = strategy_body(), "not-a-real-hash"
        async with AsyncSession(scratch_engine, expire_on_commit=False) as s:
            user = accounts.User(email=m.DEMO_EMAIL, password_hash=stand_in)
            ws = accounts.Workspace(name=m.DEMO_WORKSPACE)
            s.add_all([user, ws])
            await s.flush()
            s.add(
                accounts.Membership(workspace_id=ws.id, user_id=user.id, role=accounts.Role.owner)
            )
            brand = brands.Brand(workspace_id=ws.id, website_url=None)
            s.add(brand)
            await s.flush()
            s.add(
                brands.BrandProfileVersion(
                    workspace_id=ws.id, brand_id=brand.id, version=1, fields=profile(), edited=[]
                )
            )
            s.add(
                strategy.Strategy(
                    workspace_id=ws.id,
                    brand_id=brand.id,
                    fields={k: v for k, v in body.items() if k != "autopilot"},
                    autopilot=False,
                    saved_at=None,
                )
            )
            await s.commit()

        seeded = await m.seed(scratch_engine, FAKE)

        assert seeded.brand_id == brand.id
        assert await jobs_of(scratch_engine, "strategy_pillars") == []
        assert await jobs_of(scratch_engine, "manual_profile") == []  # a profile was there
        (row,) = await rows(scratch_engine, "SELECT saved_at, fields FROM strategies")
        assert row["saved_at"] is not None
        assert [p["name"] for p in row["fields"]["pillars"]] == [p["name"] for p in body["pillars"]]

    async def test_nfr_d2_20_a_failing_step_ends_its_job_dead_and_a_rerun_resumes(
        self, scratch_engine: AsyncEngine, pinned: datetime, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        m = seed_mod()
        reg = importlib.import_module("app.providers.registry")
        base = importlib.import_module("app.providers.text.base")
        real_build = m.build_registry

        class NoCalendar(FakeTextProvider):
            async def complete_json(self, **kw: Any) -> Any:
                if kw["output"].__name__ == "CalendarIdeas":
                    raise base.ProviderError("http_400", retryable=False)
                return await super().complete_json(**kw)

        def failing(settings: Settings, engine: AsyncEngine) -> Any:
            built = real_build(settings, engine)
            return reg.ProviderRegistry(
                engine,
                text_providers={"fake": NoCalendar()},
                default=reg.Route("fake", "fake"),
                image_providers=built.image_providers,
                image_route=built.image_route,
                moderation=built.moderation,
            )

        monkeypatch.setattr(m, "build_registry", failing)
        with pytest.raises(app_error_cls()) as caught:
            await m.seed(scratch_engine, FAKE)
        assert caught.value.code == "provider_error"
        (calendar_job,) = await jobs_of(scratch_engine, "calendar_generation")
        assert calendar_job["status"] == "dead"
        assert calendar_job["error"]["code"] == "provider_error"
        assert await count(scratch_engine, "SELECT count(*) AS n FROM calendar_slots") == 0

        monkeypatch.setattr(m, "build_registry", real_build)
        await m.seed(scratch_engine, FAKE)
        assert len(await jobs_of(scratch_engine, "manual_profile")) == 1
        assert await count(scratch_engine, "SELECT count(*) AS n FROM calendar_slots") > 0
        assert await count(scratch_engine, "SELECT count(*) AS n FROM posts") == 3

    async def test_nfr_d2_20_a_deleted_post_is_generated_again(
        self, scratch_engine: AsyncEngine, pinned: datetime
    ) -> None:
        m = seed_mod()
        await m.seed(scratch_engine, FAKE)
        async with scratch_engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM posts WHERE id = (SELECT id FROM posts ORDER BY id LIMIT 1)")
            )
        assert len(await jobs_of(scratch_engine, "post_generation")) == 3

        await m.seed(scratch_engine, FAKE)

        assert len(await jobs_of(scratch_engine, "post_generation")) == 4
        assert await count(scratch_engine, "SELECT count(*) AS n FROM posts") == 3

    async def test_nfr_d2_20_an_interrupted_seed_leaves_no_pending_job(
        self, scratch_engine: AsyncEngine, pinned: datetime, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        m = seed_mod()
        handler = importlib.import_module("app.workers.handlers.post_generation")
        real_run = handler.run
        reached = asyncio.Event()

        async def hangs(*args: Any, **kwargs: Any) -> Any:
            reached.set()
            await asyncio.Event().wait()  # until cancelled, as Ctrl-C does under asyncio.run

        monkeypatch.setattr(handler, "run", hangs)
        task = asyncio.create_task(m.seed(scratch_engine, FAKE))
        await asyncio.wait_for(reached.wait(), 30)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        (job,) = await jobs_of(scratch_engine, "post_generation")
        assert job["status"] == "cancelled"
        assert job["locked_by"] is None
        pending = "SELECT count(*) AS n FROM jobs WHERE status IN ('queued', 'running')"
        assert await count(scratch_engine, pending) == 0

        monkeypatch.setattr(handler, "run", real_run)
        await m.seed(scratch_engine, FAKE)
        assert await count(scratch_engine, "SELECT count(*) AS n FROM posts") == 3

    async def test_nfr_d2_20_a_rerun_after_an_edit_changes_nothing(
        self, scratch_engine: AsyncEngine, pinned: datetime
    ) -> None:
        m = seed_mod()
        first = await m.seed(scratch_engine, FAKE)
        # What PATCH /v1/posts/{post_id} leaves behind while no worker has run the recheck yet.
        async with scratch_engine.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE post_variants SET text = 'Edited by hand', review_flags ="
                    ' review_flags || \'[{"level": "block", "code": "recheck_pending",'
                    ' "message": "Checking the edit.", "match": null}]\'::jsonb'
                    " WHERE post_id = (SELECT id FROM posts ORDER BY id LIMIT 1)"
                )
            )
            await conn.execute(
                text(
                    "UPDATE posts SET version = 2"
                    " WHERE id = (SELECT id FROM posts ORDER BY id LIMIT 1)"
                )
            )
        before = await table_counts(scratch_engine)

        assert await m.seed(scratch_engine, FAKE) == first

        assert await table_counts(scratch_engine) == before
        assert await count(scratch_engine, "SELECT count(*) AS n FROM posts") == 3

    async def test_nfr_d2_20_two_concurrent_seeds_agree(
        self, scratch_engine: AsyncEngine, pinned: datetime
    ) -> None:
        m = seed_mod()
        a, b = await asyncio.gather(m.seed(scratch_engine, FAKE), m.seed(scratch_engine, FAKE))
        assert a == b
        for table, expected in (("users", 1), ("workspaces", 1), ("posts", 3), ("brands", 1)):
            assert await count(scratch_engine, f"SELECT count(*) AS n FROM {table}") == expected  # noqa: S608

    async def test_nfr_d2_20_a_blocked_post_fails_the_seed(
        self, scratch_engine: AsyncEngine, pinned: datetime, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gate = importlib.import_module("app.services.compliance.gate")

        async def blocking(*args: Any, **kwargs: Any) -> list[Any]:
            return [gate.ReviewFlag(level="block", code="banned_word", message="Banned.")]

        monkeypatch.setattr(gate, "check", blocking)
        with pytest.raises(SystemExit) as caught:
            await seed_mod().seed(scratch_engine, FAKE)
        message = str(caught.value.code)
        post_ids = [str(r["id"]) for r in await rows(scratch_engine, "SELECT id FROM posts")]
        assert post_ids
        assert "blocked" in message
        assert "banned_word" in message
        assert any(p in message for p in post_ids)

    async def test_nfr_d2_20_real_providers_are_refused_before_the_engine_is_used(self) -> None:
        class Stub:
            def __getattribute__(self, name: str) -> Any:
                raise AssertionError(f"the engine was used: {name}")

        real = Settings(
            _env_file=None,
            providers="real",
            openai_api_key="sk-test",
            email_from="a@example.com",
            smtp_host="smtp.example.com",
        )
        with pytest.raises(SystemExit) as caught:
            await seed_mod().seed(Stub(), real)
        assert "PROVIDERS=fake" in str(caught.value.code)

    def test_nfr_d2_20_importing_the_module_has_no_side_effects(self) -> None:
        env = {**os.environ, "DATABASE_URL": "postgresql+asyncpg://nobody:x@127.0.0.1:1/none"}
        done = subprocess.run(  # noqa: S603
            [
                sys.executable,
                "-c",
                "import app.seed as s; "
                "print(all(hasattr(s, n) for n in ('seed', 'main', 'DEMO_EMAIL')))",
            ],
            cwd=API_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert done.returncode == 0, done.stderr
        assert done.stdout.strip() == "True"
        assert done.stderr == ""
