import importlib
import json
import uuid
from collections.abc import AsyncIterator, Iterator
from decimal import Decimal
from typing import Any

import httpx2
import openai
import pytest
import structlog
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from tests.conftest import Committed
from tests.helpers import accounts, add_job, sql

OK = '{"name": "Nori"}'
KEY = "sk-test-123"


class Dish(BaseModel):
    name: str


def registry_mod() -> Any:
    return importlib.import_module("app.providers.registry")


def base_mod() -> Any:
    return importlib.import_module("app.providers.text.base")


def fake_mod() -> Any:
    return importlib.import_module("app.providers.text.fake")


def pricing() -> Any:
    return importlib.import_module("app.providers.pricing")


def app_error_cls() -> Any:
    return importlib.import_module("app.core.errors").AppError


def fake(*script: Any) -> Any:
    return fake_mod().FakeTextProvider(list(script))


def provider_error(code: str, *, retryable: bool) -> Any:
    return base_mod().ProviderError(code, retryable=retryable)


def make_registry(
    engine: AsyncEngine,
    primary: Any,
    *,
    secondary: Any = None,
    fallback: bool = False,
) -> Any:
    """Primary fake is fake/fake. With `fallback`, a second fake is openai/gpt-4o-mini."""
    mod = registry_mod()
    providers = {"fake": primary}
    if secondary is not None:
        providers["openai"] = secondary
    return mod.ProviderRegistry(
        engine,
        text_providers=providers,
        default=mod.Route("fake", "fake"),
        fallback=mod.Route("openai", "gpt-4o-mini") if fallback else None,
    )


async def usage_rows(engine: AsyncEngine, workspace_id: uuid.UUID) -> list[dict[str, Any]]:
    """Rows seen from a brand-new connection, so only committed rows count."""
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT * FROM usage_records WHERE workspace_id = :w ORDER BY created_at, id"),
            {"w": workspace_id},
        )
        return [dict(r._mapping) for r in result]


def log_lines(out: str) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    for raw in out.splitlines():
        try:
            parsed = json.loads(raw)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            lines.append(parsed)
    return lines


def events(out: str, name: str) -> list[dict[str, Any]]:
    return [line for line in log_lines(out) if line.get("event") == name]


@pytest.fixture(autouse=True)
def json_logging() -> Iterator[None]:
    importlib.import_module("app.core.logging").configure_logging("INFO")
    yield
    structlog.reset_defaults()


@pytest.fixture
async def second_workspace(committed: Committed) -> AsyncIterator[uuid.UUID]:
    async with AsyncSession(committed.engine, expire_on_commit=False) as s:
        ws = accounts().Workspace(name="Second Kitchen")
        s.add(ws)
        await s.commit()
    try:
        yield ws.id
    finally:
        await sql(committed.engine, "DELETE FROM workspaces WHERE id = :i", i=ws.id)


async def run(registry: Any, workspace_id: uuid.UUID, **kwargs: Any) -> Any:
    return await registry.structured(
        Dish, workspace_id=workspace_id, system="SYSTEM-SECRET", prompt="PROMPT-SECRET", **kwargs
    )


class TestFR_L2:
    async def test_fr_l2_2_deleting_a_job_nulls_job_id_on_its_usage_rows(
        self, committed: Committed, fake_providers: Any
    ) -> None:
        fake_providers.text_providers["fake"].script.append(OK)
        job_id = await add_job(committed.engine, committed.workspace_id)
        await run(fake_providers, committed.workspace_id, job_id=job_id)
        before = await usage_rows(committed.engine, committed.workspace_id)
        assert [r["job_id"] for r in before] == [job_id]

        await sql(committed.engine, "DELETE FROM jobs WHERE id = :i", i=job_id)

        after = await usage_rows(committed.engine, committed.workspace_id)
        assert len(after) == 1
        assert after[0]["job_id"] is None

    async def test_fr_l2_2_deleting_a_workspace_removes_only_its_usage_rows(
        self, committed: Committed, fake_providers: Any, second_workspace: uuid.UUID
    ) -> None:
        fake_providers.text_providers["fake"].script.extend([OK, OK])
        await run(fake_providers, committed.workspace_id)
        await run(fake_providers, second_workspace)

        await sql(committed.engine, "DELETE FROM workspaces WHERE id = :i", i=second_workspace)

        assert await usage_rows(committed.engine, second_workspace) == []
        assert len(await usage_rows(committed.engine, committed.workspace_id)) == 1

    async def test_fr_l2_3_success_returns_the_model_and_commits_one_usage_row(
        self, committed: Committed, fake_providers: Any
    ) -> None:
        fake_providers.text_providers["fake"].script.append(OK)
        job_id = await add_job(committed.engine, committed.workspace_id)

        result = await fake_providers.structured(
            Dish,
            workspace_id=committed.workspace_id,
            system="You are a chef.",
            prompt="Name a dish.",
            job_id=job_id,
        )

        assert isinstance(result, Dish)
        assert result.name == "Nori"
        rows = await usage_rows(committed.engine, committed.workspace_id)
        assert len(rows) == 1
        row = rows[0]
        assert row["workspace_id"] == committed.workspace_id
        assert row["job_id"] == job_id
        assert (row["provider"], row["model"]) == ("fake", "fake")
        assert row["input_tokens"] == (len("You are a chef.") + len("Name a dish.")) // 4
        assert row["output_tokens"] == len(OK) // 4
        assert row["cost_usd"] == pricing().cost_usd(
            "fake", "fake", row["input_tokens"], row["output_tokens"]
        )
        assert row["duration_ms"] >= 0
        assert row["error"] is None

    async def test_fr_l2_3_cost_comes_from_the_price_table(self, committed: Committed) -> None:
        priced = make_registry(committed.engine, fake(), secondary=fake(OK), fallback=True)
        # Route to the openai-named fake explicitly so the price is non-zero.
        result = await priced.structured(
            Dish,
            workspace_id=committed.workspace_id,
            system="s",
            prompt="x" * 4000,
            provider="openai",
            model="gpt-4o-mini",
        )
        assert result.name == "Nori"
        (row,) = await usage_rows(committed.engine, committed.workspace_id)
        assert (row["provider"], row["model"]) == ("openai", "gpt-4o-mini")
        assert row["input_tokens"] == (1 + 4000) // 4
        assert row["cost_usd"] == pricing().cost_usd(
            "openai", "gpt-4o-mini", row["input_tokens"], row["output_tokens"]
        )
        assert row["cost_usd"] > Decimal(0)

    async def test_fr_l2_4_each_workspace_gets_its_own_usage_row(
        self, committed: Committed, fake_providers: Any, second_workspace: uuid.UUID
    ) -> None:
        fake_providers.text_providers["fake"].script.extend([OK, OK])
        await run(fake_providers, committed.workspace_id)
        await run(fake_providers, second_workspace)

        first = await usage_rows(committed.engine, committed.workspace_id)
        second = await usage_rows(committed.engine, second_workspace)
        assert [r["workspace_id"] for r in first] == [committed.workspace_id]
        assert [r["workspace_id"] for r in second] == [second_workspace]

    async def test_fr_l2_5_provider_call_log_line_has_the_fields_and_no_secrets(
        self, committed: Committed, capsys: pytest.CaptureFixture[str]
    ) -> None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            body = {
                "id": "c1",
                "object": "chat.completion",
                "created": 0,
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": '{"name": "OUTPUT-SECRET"}'},
                    }
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
            }
            return httpx2.Response(200, json=body)

        client = openai.AsyncOpenAI(
            api_key=KEY,
            http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
            max_retries=0,
        )
        provider = importlib.import_module("app.providers.text.openai").OpenAITextProvider(client)
        mod = registry_mod()
        registry = mod.ProviderRegistry(
            committed.engine,
            text_providers={"openai": provider},
            default=mod.Route("openai", "gpt-4o-mini"),
        )
        job_id = await add_job(committed.engine, committed.workspace_id)

        await run(registry, committed.workspace_id, job_id=job_id)

        out = capsys.readouterr().out
        (line,) = events(out, "provider_call")
        assert line["provider"] == "openai"
        assert line["model"] == "gpt-4o-mini"
        assert str(committed.workspace_id) in str(line["workspace_id"])
        assert str(job_id) in str(line["job_id"])
        assert line["input_tokens"] == 12
        assert line["output_tokens"] == 5
        assert Decimal(str(line["cost_usd"])) == pricing().cost_usd("openai", "gpt-4o-mini", 12, 5)
        assert line["duration_ms"] >= 0
        assert "error" in line
        assert line["error"] is None
        for secret in ("SYSTEM-SECRET", "PROMPT-SECRET", "OUTPUT-SECRET", KEY):
            assert secret not in out

    async def test_fr_l2_5_failed_call_is_logged_without_secrets(
        self, committed: Committed, capsys: pytest.CaptureFixture[str]
    ) -> None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(401, json={"error": {"message": "BODY-SECRET " + KEY}})

        client = openai.AsyncOpenAI(
            api_key=KEY,
            http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
            max_retries=0,
        )
        provider = importlib.import_module("app.providers.text.openai").OpenAITextProvider(client)
        mod = registry_mod()
        registry = mod.ProviderRegistry(
            committed.engine,
            text_providers={"openai": provider},
            default=mod.Route("openai", "gpt-4o-mini"),
        )

        with pytest.raises(app_error_cls()):
            await run(registry, committed.workspace_id)

        out = capsys.readouterr().out
        (line,) = events(out, "provider_call")
        assert line["error"] == "http_401"
        for secret in ("SYSTEM-SECRET", "PROMPT-SECRET", "BODY-SECRET", KEY):
            assert secret not in out


class TestFR_E7:
    @pytest.mark.parametrize(
        "route",
        [{"provider": "anthropic"}, {"provider": "fake", "model": "gpt-9"}],
        ids=["unknown_provider", "unknown_model"],
    )
    async def test_fr_e7_6_unsupported_route_is_422_before_any_call(
        self, committed: Committed, fake_providers: Any, route: dict[str, str]
    ) -> None:
        with pytest.raises(app_error_cls()) as exc:
            await run(fake_providers, committed.workspace_id, **route)
        assert exc.value.code == "unsupported_provider"
        assert exc.value.status == 422
        assert exc.value.details == {"supported": {"fake": ["fake"]}}
        assert fake_providers.text_providers["fake"].calls == []
        assert await usage_rows(committed.engine, committed.workspace_id) == []

    async def test_fr_e7_6_provider_without_a_price_entry_is_unsupported(
        self, committed: Committed
    ) -> None:
        # Registered but unpriced: "openai"/"gpt-9" is not in PRICES.
        registry = make_registry(committed.engine, fake(OK), secondary=fake(OK))
        with pytest.raises(app_error_cls()) as exc:
            await run(registry, committed.workspace_id, provider="openai", model="gpt-9")
        assert exc.value.code == "unsupported_provider"
        assert exc.value.status == 422
        assert await usage_rows(committed.engine, committed.workspace_id) == []

    async def test_fr_e7_7_fake_mode_registers_only_the_fake_and_ignores_text_settings(
        self,
    ) -> None:
        settings = importlib.import_module("app.core.settings").Settings
        engine = create_async_engine("postgresql+asyncpg://u:p@localhost/none")
        try:
            mod = registry_mod()
            registry = mod.build_registry(
                settings(
                    _env_file=None,
                    text_fallback_provider="openai",
                    text_fallback_model="gpt-4.1-mini",
                ),
                engine,
            )
            assert isinstance(
                registry.moderation,
                importlib.import_module("app.providers.moderation.fake").FakeModerationProvider,
            )
            assert set(registry.text_providers) == {"fake"}
            assert isinstance(registry.text_providers["fake"], fake_mod().FakeTextProvider)
            assert registry.default == mod.Route("fake", "fake")
            assert registry.fallback is None
        finally:
            await engine.dispose()

    async def test_fr_e7_7_real_mode_registers_only_openai_with_the_configured_routes(
        self,
    ) -> None:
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
                    text_fallback_provider="openai",
                    text_fallback_model="gpt-4.1-mini",
                ),
                engine,
            )
            assert set(registry.text_providers) == {"openai"}
            provider = registry.text_providers["openai"]
            oai_mod = importlib.import_module("app.providers.text.openai")
            assert isinstance(provider, oai_mod.OpenAITextProvider)
            assert registry.default == mod.Route("openai", "gpt-4o-mini")
            assert registry.fallback == mod.Route("openai", "gpt-4.1-mini")
            clients = [v for v in vars(provider).values() if isinstance(v, openai.AsyncOpenAI)]
            assert len(clients) == 1
            assert clients[0].max_retries == 2
            moderation = registry.moderation
            assert isinstance(
                moderation,
                importlib.import_module("app.providers.moderation.openai").OpenAIModerationProvider,
            )
            mod_clients = [
                v for v in vars(moderation).values() if isinstance(v, openai.AsyncOpenAI)
            ]
            assert len(mod_clients) == 1
            assert mod_clients[0] is clients[0]
        finally:
            await engine.dispose()


class TestNFR_R4:
    async def test_nfr_r4_11_invalid_then_valid_output_retries_once(
        self, committed: Committed, capsys: pytest.CaptureFixture[str]
    ) -> None:
        primary = fake("not json", OK)
        registry = make_registry(committed.engine, primary)

        result = await run(registry, committed.workspace_id)

        assert result.name == "Nori"
        assert len(primary.calls) == 2
        assert primary.calls[0] == primary.calls[1]
        assert len(await usage_rows(committed.engine, committed.workspace_id)) == 2
        warnings = events(capsys.readouterr().out, "provider_invalid_output")
        assert len(warnings) == 1
        assert warnings[0]["provider"] == "fake"
        assert warnings[0]["model"] == "fake"
        assert warnings[0]["attempt"] == 1

    @pytest.mark.parametrize(
        "bad", ["not json", "{}", ""], ids=["not_json", "missing_field", "empty"]
    )
    async def test_nfr_r4_12_invalid_twice_is_502_with_exactly_two_attempts(
        self, committed: Committed, bad: str
    ) -> None:
        primary = fake(bad, bad, OK)  # the valid third item must never be reached
        registry = make_registry(committed.engine, primary)

        with pytest.raises(app_error_cls()) as exc:
            await run(registry, committed.workspace_id)

        assert exc.value.code == "provider_invalid_output"
        assert exc.value.status == 502
        assert len(primary.calls) == 2
        assert len(primary.script) == 1
        assert len(await usage_rows(committed.engine, committed.workspace_id)) == 2

    async def test_nfr_r4_13_retryable_error_fails_over_to_the_fallback(
        self, committed: Committed, capsys: pytest.CaptureFixture[str]
    ) -> None:
        primary = fake(provider_error("http_503", retryable=True))
        secondary = fake(OK)
        registry = make_registry(committed.engine, primary, secondary=secondary, fallback=True)

        result = await run(registry, committed.workspace_id)

        assert result.name == "Nori"
        rows = {
            (r["provider"], r["model"]): r
            for r in await usage_rows(committed.engine, committed.workspace_id)
        }
        assert set(rows) == {("fake", "fake"), ("openai", "gpt-4o-mini")}
        failed = rows[("fake", "fake")]
        assert failed["error"] == "http_503"
        assert (failed["input_tokens"], failed["output_tokens"]) == (0, 0)
        assert failed["cost_usd"] == 0
        assert rows[("openai", "gpt-4o-mini")]["error"] is None
        (warning,) = events(capsys.readouterr().out, "provider_fallback")
        assert warning["from_provider"] == "fake"
        assert warning["from_model"] == "fake"
        assert warning["to_provider"] == "openai"
        assert warning["to_model"] == "gpt-4o-mini"
        assert warning["error"] == "http_503"

    async def test_nfr_r4_14_retryable_error_without_a_fallback_is_502(
        self, committed: Committed
    ) -> None:
        registry = make_registry(committed.engine, fake(provider_error("http_503", retryable=True)))

        with pytest.raises(app_error_cls()) as exc:
            await run(registry, committed.workspace_id)

        assert exc.value.code == "provider_error"
        assert exc.value.status == 502
        assert "http_503" in exc.value.message
        assert len(await usage_rows(committed.engine, committed.workspace_id)) == 1

    async def test_nfr_r4_14_retryable_error_on_primary_and_fallback_is_502(
        self, committed: Committed
    ) -> None:
        registry = make_registry(
            committed.engine,
            fake(provider_error("http_503", retryable=True)),
            secondary=fake(provider_error("http_429", retryable=True)),
            fallback=True,
        )

        with pytest.raises(app_error_cls()) as exc:
            await run(registry, committed.workspace_id)

        assert exc.value.code == "provider_error"
        assert exc.value.status == 502
        assert "http_" in exc.value.message
        rows = await usage_rows(committed.engine, committed.workspace_id)
        assert sorted(r["error"] for r in rows) == ["http_429", "http_503"]

    async def test_nfr_r4_15_non_retryable_error_never_fails_over(
        self, committed: Committed
    ) -> None:
        secondary = fake(OK)
        registry = make_registry(
            committed.engine,
            fake(provider_error("http_401", retryable=False)),
            secondary=secondary,
            fallback=True,
        )

        with pytest.raises(app_error_cls()) as exc:
            await run(registry, committed.workspace_id)

        assert exc.value.code == "provider_error"
        assert exc.value.status == 502
        assert "http_401" in exc.value.message
        assert secondary.calls == []
        assert len(await usage_rows(committed.engine, committed.workspace_id)) == 1
