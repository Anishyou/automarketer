import asyncio
import importlib
import json
import re
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
import structlog
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from tests.conftest import Committed
from tests.helpers import accounts, sql

SUBJECT = "ZZ-UNIQUE-SUBJECT-ZZ"


def imod(name: str) -> Any:
    return importlib.import_module(f"app.providers.image.{name}")


def registry_mod() -> Any:
    return importlib.import_module("app.providers.registry")


def app_error_cls() -> Any:
    return importlib.import_module("app.core.errors").AppError


def provider_error(code: str, *, retryable: bool) -> Any:
    return importlib.import_module("app.providers.text.base").ProviderError(
        code, retryable=retryable
    )


def make_registry(engine: AsyncEngine, provider: Any = None, **kw: Any) -> Any:
    mod = registry_mod()
    kw.setdefault("image_providers", {"fake": provider or imod("fake").FakeImageProvider()})
    kw.setdefault("image_route", mod.Route("fake", "fake"))
    kw.setdefault(
        "moderation",
        importlib.import_module("app.providers.moderation.fake").FakeModerationProvider(),
    )
    return mod.ProviderRegistry(engine, text_providers={}, default=mod.Route("fake", "fake"), **kw)


async def usage_rows(engine: AsyncEngine, workspace_id: uuid.UUID) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT * FROM usage_records WHERE workspace_id = :w ORDER BY created_at, id"),
            {"w": workspace_id},
        )
        return [dict(r._mapping) for r in result]


def events(out: str, name: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for raw in out.splitlines():
        try:
            parsed = json.loads(raw)
        except ValueError:
            continue
        if isinstance(parsed, dict) and parsed.get("event") == name:
            found.append(parsed)
    return found


@pytest.fixture(autouse=True)
def json_logging() -> Iterator[None]:
    importlib.import_module("app.core.logging").configure_logging("INFO")
    yield
    structlog.reset_defaults()


async def new_workspace(engine: AsyncEngine) -> uuid.UUID:
    async with AsyncSession(engine, expire_on_commit=False) as s:
        ws = accounts().Workspace(name="Extra Kitchen")
        s.add(ws)
        await s.commit()
    return uuid.UUID(str(ws.id))


@pytest.fixture
async def extra_workspaces(committed: Committed) -> AsyncIterator[list[uuid.UUID]]:
    ids: list[uuid.UUID] = []
    try:
        for _ in range(2):
            ids.append(await new_workspace(committed.engine))
        yield ids
    finally:
        for i in ids:
            await sql(committed.engine, "DELETE FROM workspaces WHERE id = :i", i=i)


async def new_brand(engine: AsyncEngine, workspace_id: uuid.UUID) -> uuid.UUID:
    brand = importlib.import_module("app.domain.brands").Brand(
        workspace_id=workspace_id, website_url="https://example.com/"
    )
    async with AsyncSession(engine, expire_on_commit=False) as s:
        s.add(brand)
        await s.commit()
    return uuid.UUID(str(brand.id))


def spec(subject: str = "Ramen bowl", **kw: Any) -> Any:
    return imod("base").PromptSpec(subject=subject, **kw)


def storage_at(root: Path) -> Any:
    return importlib.import_module("app.providers.storage.local").LocalDiskStorage(root=root)


class TestFR_E3:
    async def test_fr_e3_7_images_returns_batch_and_commits_one_usage_row(
        self, committed: Committed
    ) -> None:
        registry = make_registry(committed.engine)
        s = spec(style="warm", n=2, seed=3)
        batch = await registry.images(s, workspace_id=committed.workspace_id)
        assert batch.prompt == imod("base").build_prompt(s)
        assert (batch.provider, batch.model) == ("fake", "fake")
        assert len(batch.images) == 2
        (row,) = await usage_rows(committed.engine, committed.workspace_id)
        assert (row["provider"], row["model"]) == ("fake", "fake")
        assert row["error"] is None
        assert row["cost_usd"] == 0

    async def test_fr_e3_7_provider_error_is_502_and_recorded(self, committed: Committed) -> None:
        provider = imod("fake").FakeImageProvider([provider_error("http_500", retryable=True)])
        registry = make_registry(committed.engine, provider)
        with pytest.raises(app_error_cls()) as exc:
            await registry.images(spec(), workspace_id=committed.workspace_id)
        assert (exc.value.code, exc.value.status) == ("provider_error", 502)
        (row,) = await usage_rows(committed.engine, committed.workspace_id)
        assert row["error"] == "http_500"
        assert row["cost_usd"] == 0

    async def test_fr_e3_7_no_image_route_is_422_and_writes_no_row(
        self, committed: Committed
    ) -> None:
        mod = registry_mod()
        registry = mod.ProviderRegistry(
            committed.engine, text_providers={}, default=mod.Route("fake", "fake")
        )
        with pytest.raises(app_error_cls()) as exc:
            await registry.images(spec(), workspace_id=committed.workspace_id)
        assert (exc.value.code, exc.value.status) == ("unsupported_provider", 422)
        assert await usage_rows(committed.engine, committed.workspace_id) == []

    async def test_fr_e3_8_build_registry_fake_mode(self) -> None:
        settings = importlib.import_module("app.core.settings").Settings
        engine = create_async_engine("postgresql+asyncpg://u:p@localhost/none")
        try:
            mod = registry_mod()
            registry = mod.build_registry(settings(_env_file=None), engine)
            assert set(registry.image_providers) == {"fake"}
            assert registry.image_route == mod.Route("fake", "fake")
        finally:
            await engine.dispose()

    async def test_fr_e3_8_build_registry_real_mode(self) -> None:
        import openai

        settings = importlib.import_module("app.core.settings").Settings
        engine = create_async_engine("postgresql+asyncpg://u:p@localhost/none")
        try:
            mod = registry_mod()
            registry = mod.build_registry(
                settings(
                    _env_file=None,
                    providers="real",
                    openai_api_key="sk-test-123",
                    smtp_host="smtp.example.com",
                    email_from="hello@example.com",
                ),
                engine,
            )
            assert set(registry.image_providers) == {"openai"}
            provider = registry.image_providers["openai"]
            assert isinstance(provider, imod("openai").OpenAIImageProvider)
            assert registry.image_route == mod.Route("openai", "gpt-image-1")
            image_clients = [
                v for v in vars(provider).values() if isinstance(v, openai.AsyncOpenAI)
            ]
            text_provider = registry.text_providers["openai"]
            text_clients = [
                v for v in vars(text_provider).values() if isinstance(v, openai.AsyncOpenAI)
            ]
            assert len(image_clients) == 1
            assert image_clients[0] is text_clients[0]
        finally:
            await engine.dispose()

    async def test_fr_e3_12_generate_persists_assets_in_order(
        self, committed: Committed, tmp_path: Path
    ) -> None:
        gen = importlib.import_module("app.services.image_generation").generate
        assets = importlib.import_module("app.services.assets")
        keys = importlib.import_module("app.providers.storage.keys")
        ws = committed.workspace_id
        brand_id = await new_brand(committed.engine, ws)
        storage = storage_at(tmp_path / "root")
        registry = make_registry(committed.engine)
        specs = [spec("Ramen", n=2, seed=11), spec("Gyoza", n=1, aspect="9:16")]

        async with AsyncSession(committed.engine, expire_on_commit=False) as db:
            views = await gen(
                db, storage, registry, workspace_id=ws, brand_id=brand_id, specs=specs
            )
            listed, _ = await assets.list_for_brand(db, ws, brand_id, None, 50)

        build_prompt = imod("base").build_prompt
        derived_seed = (
            (
                await imod("fake")
                .FakeImageProvider()
                .generate(
                    model="fake", prompt=build_prompt(specs[1]), aspect="9:16", n=1, seed=None
                )
            )
            .images[0]
            .seed
        )
        assert len(views) == 3
        expected = [
            (build_prompt(specs[0]), 11),
            (build_prompt(specs[0]), 12),
            (build_prompt(specs[1]), derived_seed),
        ]
        for view, (prompt, seed) in zip(views, expected, strict=True):
            a = view.asset
            assert (a.source, a.type, a.created_by) == ("generated", "image", None)
            assert a.prompt_used == prompt
            assert (a.provider, a.model, a.seed) == ("fake", "fake", seed)
            assert view.derived
            for row in [a, *view.derived]:
                assert (row.prompt_used, row.provider, row.model, row.seed) == (
                    prompt,
                    "fake",
                    "fake",
                    seed,
                )
                assert await storage.get(keys.asset_key(ws, brand_id, row.id, row.ext))
        assert {v.asset.id for v in views} <= {v.asset.id for v in listed}

    async def test_fr_e3_13_failure_writes_nothing(
        self, committed: Committed, tmp_path: Path
    ) -> None:
        gen = importlib.import_module("app.services.image_generation").generate
        ws = committed.workspace_id
        brand_id = await new_brand(committed.engine, ws)
        root = tmp_path / "root"
        storage = storage_at(root)

        class FailOnBoom(imod("fake").FakeImageProvider):  # type: ignore[misc]
            async def generate(self, **kw: Any) -> Any:
                if "Boom" in kw["prompt"]:
                    raise provider_error("http_500", retryable=True)
                return await super().generate(**kw)

        registry = make_registry(committed.engine, FailOnBoom())
        specs = [spec("Ramen"), spec("Boom"), spec("Gyoza")]
        async with AsyncSession(committed.engine, expire_on_commit=False) as db:
            with pytest.raises(app_error_cls()) as exc:
                await gen(db, storage, registry, workspace_id=ws, brand_id=brand_id, specs=specs)
        assert (exc.value.code, exc.value.status) == ("provider_error", 502)
        async with committed.engine.connect() as conn:
            count = await conn.scalar(
                text("SELECT count(*) FROM assets WHERE brand_id = :b"), {"b": brand_id}
            )
        assert count == 0
        assert not root.exists() or not [p for p in root.rglob("*") if p.is_file()]

    @pytest.mark.parametrize("count", [0, 6])
    async def test_fr_e3_13_bad_spec_count_is_422_before_any_call(
        self, committed: Committed, tmp_path: Path, count: int
    ) -> None:
        gen = importlib.import_module("app.services.image_generation").generate
        ws = committed.workspace_id
        brand_id = await new_brand(committed.engine, ws)
        provider = imod("fake").FakeImageProvider()
        registry = make_registry(committed.engine, provider)
        async with AsyncSession(committed.engine, expire_on_commit=False) as db:
            with pytest.raises(app_error_cls()) as exc:
                await gen(
                    db,
                    storage_at(tmp_path / "root"),
                    registry,
                    workspace_id=ws,
                    brand_id=brand_id,
                    specs=[spec() for _ in range(count)],
                )
        assert (exc.value.code, exc.value.status) == ("invalid_request", 422)
        assert provider.calls == []
        assert await usage_rows(committed.engine, ws) == []

    async def test_fr_e3_13_foreign_brand_is_404_before_any_call(
        self, committed: Committed, tmp_path: Path, extra_workspaces: list[uuid.UUID]
    ) -> None:
        gen = importlib.import_module("app.services.image_generation").generate
        foreign = await new_brand(committed.engine, extra_workspaces[0])
        provider = imod("fake").FakeImageProvider()
        registry = make_registry(committed.engine, provider)
        async with AsyncSession(committed.engine, expire_on_commit=False) as db:
            with pytest.raises(app_error_cls()) as exc:
                await gen(
                    db,
                    storage_at(tmp_path / "root"),
                    registry,
                    workspace_id=committed.workspace_id,
                    brand_id=foreign,
                    specs=[spec()],
                )
        assert (exc.value.code, exc.value.status) == ("brand_not_found", 404)
        assert provider.calls == []
        assert await usage_rows(committed.engine, committed.workspace_id) == []

    async def test_fr_e3_14_generated_provenance_and_columns(
        self, db_session: AsyncSession, workspace: Any
    ) -> None:
        brand = importlib.import_module("app.domain.brands").Brand(
            workspace_id=workspace.id, website_url="https://example.com/"
        )
        db_session.add(brand)
        await db_session.flush()
        asset = importlib.import_module("app.domain.assets").Asset(
            workspace_id=workspace.id,
            brand_id=brand.id,
            variant="original",
            type="image",
            source="generated",
            name="x",
            ext="png",
            size_bytes=1,
        )
        with pytest.raises(IntegrityError) as exc:
            async with db_session.begin_nested():
                db_session.add(asset)
                await db_session.flush()
        assert "generated_provenance" in str(exc.value)

        rows = await db_session.execute(
            text(
                "SELECT column_name, data_type, character_maximum_length, is_nullable "
                "FROM information_schema.columns WHERE table_name = 'assets' "
                "AND column_name IN ('prompt_used', 'provider', 'model', 'seed')"
            )
        )
        found = {r[0]: (r[1], r[2], r[3]) for r in rows}
        assert found == {
            "prompt_used": ("text", None, "YES"),
            "provider": ("character varying", 32, "YES"),
            "model": ("character varying", 64, "YES"),
            "seed": ("bigint", None, "YES"),
        }

    async def test_fr_e3_15_logs_have_events_and_no_subject(
        self,
        committed: Committed,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        gen = importlib.import_module("app.services.image_generation").generate
        ws = committed.workspace_id
        brand_id = await new_brand(committed.engine, ws)
        registry = make_registry(committed.engine)
        specs = [spec(SUBJECT, n=2, seed=11), spec(SUBJECT + "-2", aspect="9:16")]
        async with AsyncSession(committed.engine, expire_on_commit=False) as db:
            await gen(
                db,
                storage_at(tmp_path / "root"),
                registry,
                workspace_id=ws,
                brand_id=brand_id,
                specs=specs,
            )
        out = capsys.readouterr().out
        assert len(events(out, "images_generated")) == 1
        assert len(events(out, "provider_call")) == 2
        assert "ZZ-UNIQUE-SUBJECT" not in out


class Gate:
    """A test-local ImageProvider that blocks on an Event and tracks in-flight calls."""

    def __init__(self) -> None:
        self.event = asyncio.Event()
        self.inflight: dict[str, int] = {}
        self.peak: dict[str, int] = {}
        self.total = 0
        self.total_peak = 0
        base_mod = imod("base")
        outer = self

        class _P(base_mod.ImageProvider):  # type: ignore[name-defined,misc]
            async def generate(
                self, *, model: str, prompt: str, aspect: str, n: int, seed: int | None
            ) -> Any:
                key = re.search(r"[0-9a-f-]{36}", prompt).group(0)  # type: ignore[union-attr]
                outer.inflight[key] = outer.inflight.get(key, 0) + 1
                outer.total += 1
                outer.peak[key] = max(outer.peak.get(key, 0), outer.inflight[key])
                outer.total_peak = max(outer.total_peak, outer.total)
                try:
                    await outer.event.wait()
                finally:
                    outer.inflight[key] -= 1
                    outer.total -= 1
                return (
                    await imod("fake")
                    .FakeImageProvider()
                    .generate(model=model, prompt=prompt, aspect=aspect, n=n, seed=seed)
                )

        self.provider = _P()


def gate_spec(ws: uuid.UUID) -> Any:
    return spec(str(ws), n=1)


async def until(check: Any) -> None:
    for _ in range(200):
        if check():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("condition not met")


async def advisory_locks(engine: AsyncEngine) -> int:
    async with engine.connect() as conn:
        count = await conn.scalar(text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'"))
        return int(count or 0)


class TestNFR_P5:
    async def test_nfr_p5_9_workspace_limit_holds_across_registries(
        self,
        committed: Committed,
        migrated_database_url: str,
        extra_workspaces: list[uuid.UUID],
    ) -> None:
        gate = Gate()
        engine2 = create_async_engine(migrated_database_url)
        try:
            kw = {"image_workspace_limit": 2, "image_provider_limit": 10}
            r1 = make_registry(committed.engine, gate.provider, **kw)
            r2 = make_registry(engine2, gate.provider, **kw)
            ws, other = committed.workspace_id, extra_workspaces[0]
            async with asyncio.timeout(10):
                tasks = [
                    asyncio.create_task(r.images(gate_spec(ws), workspace_id=ws))
                    for r in (r1, r2)
                    for _ in range(3)
                ]
                await until(lambda: gate.inflight.get(str(ws), 0) == 2)
                tasks.append(asyncio.create_task(r1.images(gate_spec(other), workspace_id=other)))
                await until(lambda: gate.inflight.get(str(other), 0) == 1)
                await asyncio.sleep(0.3)
                assert gate.peak[str(ws)] == 2
                gate.event.set()
                await asyncio.gather(*tasks)
            assert gate.peak[str(ws)] == 2
        finally:
            gate.event.set()
            await engine2.dispose()

    async def test_nfr_p5_10_provider_limit_holds_across_registries(
        self,
        committed: Committed,
        migrated_database_url: str,
        extra_workspaces: list[uuid.UUID],
    ) -> None:
        gate = Gate()
        engine2 = create_async_engine(migrated_database_url)
        try:
            kw = {"image_workspace_limit": 10, "image_provider_limit": 3}
            regs = [
                make_registry(committed.engine, gate.provider, **kw),
                make_registry(engine2, gate.provider, **kw),
            ]
            workspaces = [committed.workspace_id, *extra_workspaces]
            async with asyncio.timeout(10):
                tasks = [
                    asyncio.create_task(regs[i % 2].images(gate_spec(w), workspace_id=w))
                    for w in workspaces
                    for i in range(2)
                ]
                await until(lambda: gate.total == 3)
                await asyncio.sleep(0.3)
                assert gate.total_peak == 3
                gate.event.set()
                await asyncio.gather(*tasks)
            assert gate.total_peak == 3
        finally:
            gate.event.set()
            await engine2.dispose()

    async def test_nfr_p5_11_slots_are_released_on_every_exit_path(
        self, committed: Committed
    ) -> None:
        ws = committed.workspace_id
        engine = committed.engine

        async def locks_gone() -> None:
            for _ in range(40):
                if await advisory_locks(engine) == 0:
                    return
                await asyncio.sleep(0.05)
            raise AssertionError("advisory locks still held")

        async with asyncio.timeout(10):
            ok = make_registry(engine, image_workspace_limit=1)
            await ok.images(spec(), workspace_id=ws)
            await locks_gone()

            failing = make_registry(
                engine,
                imod("fake").FakeImageProvider([provider_error("http_500", retryable=True)]),
                image_workspace_limit=1,
            )
            with pytest.raises(app_error_cls()):
                await failing.images(spec(), workspace_id=ws)
            await locks_gone()

            gate = Gate()
            blocked = make_registry(engine, gate.provider, image_workspace_limit=1)
            task = asyncio.create_task(blocked.images(gate_spec(ws), workspace_id=ws))
            await until(lambda: gate.total == 1)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            await locks_gone()

            await ok.images(spec(), workspace_id=ws)


class TestNFR_S10:
    async def test_nfr_s10_11_flagged_prompt_is_rejected_before_any_call(
        self, committed: Committed
    ) -> None:
        mmod = importlib.import_module("app.providers.moderation.base")
        fmod = importlib.import_module("app.providers.moderation.fake")
        provider = imod("fake").FakeImageProvider()
        registry = make_registry(
            committed.engine,
            provider,
            moderation=fmod.FakeModerationProvider(mmod.ModerationResult(True, ["violence"])),
        )
        with pytest.raises(app_error_cls()) as exc:
            await registry.images(spec(), workspace_id=committed.workspace_id)
        assert (exc.value.code, exc.value.status) == ("prompt_rejected", 422)
        assert exc.value.details == {"categories": ["violence"]}
        assert getattr(provider, "calls", []) == []
        assert await usage_rows(committed.engine, committed.workspace_id) == []

    async def test_nfr_s10_11_moderation_provider_error_is_502_without_a_call(
        self, committed: Committed
    ) -> None:
        fmod = importlib.import_module("app.providers.moderation.fake")
        provider = imod("fake").FakeImageProvider()
        registry = make_registry(
            committed.engine,
            provider,
            moderation=fmod.FakeModerationProvider(provider_error("http_500", retryable=True)),
        )
        with pytest.raises(app_error_cls()) as exc:
            await registry.images(spec(), workspace_id=committed.workspace_id)
        assert (exc.value.code, exc.value.status) == ("provider_error", 502)
        assert await usage_rows(committed.engine, committed.workspace_id) == []

    async def test_nfr_s10_11_unflagged_prompt_generates(self, committed: Committed) -> None:
        registry = make_registry(committed.engine)
        batch = await registry.images(spec(), workspace_id=committed.workspace_id)
        assert batch.images
