"""Daily hard caps (FR-L3): the counter in rate_limits, quotas.charge, the posts cap in
post_generation.draft, the requests cap in the ProviderRegistry, the gate, and jobs that fail at
once with quota_exceeded."""

import asyncio
import importlib
import json
import uuid
from collections.abc import AsyncIterator, Iterator
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import pytest
import structlog
import structlog.testing
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.settings import Settings
from tests.conftest import Committed
from tests.helpers import add_job, client_for, job_row, make_app, make_worker, sql, wait_until
from tests.integration.test_brand_safety_gate import Net
from tests.integration.test_brand_safety_gate import registry as gate_registry
from tests.integration.test_brand_safety_gate import run as gate_run
from tests.integration.test_calendar import Env, rows, scalar
from tests.integration.test_crawl_job import HOME, make_brand
from tests.integration.test_post_generation import (
    Rig,
    add_slot,
    go,
    post_slot,
    run_worker,
)
from tests.integration.test_review import (
    job_of,
    job_of_post,
    post_row,
    ready,
    reject,
    retry,
    variant,
    with_photo,
)

OK = '{"name": "Nori"}'


class Dish(BaseModel):
    name: str


def quotas() -> Any:
    return importlib.import_module("app.services.quotas")


def rate_limit() -> Any:
    return importlib.import_module("app.services.rate_limit")


def registry_mod() -> Any:
    return importlib.import_module("app.providers.registry")


def pg() -> Any:
    return importlib.import_module("app.services.post_generation")


def app_error_cls() -> Any:
    return importlib.import_module("app.core.errors").AppError


def provider_error(code: str = "http_500", *, retryable: bool = True) -> Any:
    return importlib.import_module("app.providers.text.base").ProviderError(
        code, retryable=retryable
    )


@pytest.fixture(autouse=True)
def json_logging() -> Iterator[None]:
    importlib.import_module("app.core.logging").configure_logging("INFO")
    yield
    structlog.reset_defaults()


@pytest.fixture
async def workspaces(committed: Committed) -> AsyncIterator[list[uuid.UUID]]:
    """Workspace ids whose `quota:*` counters are deleted before and after the test. Counters
    have no workspace FK, so a made-up id is as good as a row."""
    ids = [committed.workspace_id]

    async def wipe() -> None:
        for ws in ids:
            await sql(
                committed.engine, "DELETE FROM rate_limits WHERE key LIKE :p", p=f"quota:%:{ws}"
            )

    await wipe()
    try:
        yield ids
    finally:
        await wipe()


async def take(engine: AsyncEngine, key: str, limit: int) -> bool:
    async with AsyncSession(engine) as s:
        ok: bool = await rate_limit().take_daily(s, key, limit)
        await s.commit()
    return ok


async def lock_waiter(engine: AsyncEngine) -> bool:
    """True once a backend waits on a lock in a rate_limits statement."""
    async with engine.connect() as conn:
        waiting = await conn.scalar(
            text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                " AND wait_event_type = 'Lock' AND query ILIKE '%rate_limits%'"
            )
        )
    return bool(waiting)


async def counter(engine: AsyncEngine, key: str) -> int | None:
    found = await rows(engine, "SELECT count FROM rate_limits WHERE key = :k", k=key)
    return int(found[0]["count"]) if found else None


async def a_day_later(engine: AsyncEngine, key: str) -> None:
    """The only way a test moves the day: the counter's window starts a day earlier."""
    await sql(
        engine,
        "UPDATE rate_limits SET window_start = window_start - interval '1 day' WHERE key = :k",
        k=key,
    )


def charge(engine: AsyncEngine, ws: uuid.UUID, kind: str, limit: int) -> Any:
    return quotas().charge(engine, ws, kind, limit)


async def quota_error(awaitable: Any) -> Any:
    with pytest.raises(app_error_cls()) as caught:
        await awaitable
    return caught.value


def caps(monkeypatch: pytest.MonkeyPatch, posts: int) -> None:
    monkeypatch.setattr(
        pg(), "get_settings", lambda: Settings(_env_file=None, cap_posts_per_day=posts)
    )


class TestFR_L3:
    async def test_fr_l3_2_take_daily_counts_up_to_the_limit(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        engine, key = committed.engine, f"quota:posts:{committed.workspace_id}"
        assert [await take(engine, key, 2) for _ in range(3)] == [True, True, False]
        assert await counter(engine, key) == 2

        await a_day_later(engine, key)
        assert await take(engine, key, 2) is True
        assert await counter(engine, key) == 1

    async def test_fr_l3_2_a_raised_limit_allows_and_a_lowered_limit_refuses(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        engine, key = committed.engine, f"quota:posts:{committed.workspace_id}"
        assert await take(engine, key, 3) is True
        assert await take(engine, key, 3) is True
        assert await take(engine, key, 3) is True  # count was 2, limit 3
        assert await counter(engine, key) == 3
        assert await take(engine, key, 1) is False  # limit lowered below the count
        assert await counter(engine, key) == 3

    async def test_fr_l3_2_take_daily_does_not_commit(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        key = f"quota:posts:{committed.workspace_id}"
        async with AsyncSession(committed.engine) as s:
            assert await rate_limit().take_daily(s, key, 5) is True
            await s.rollback()
        assert await counter(committed.engine, key) is None

    async def test_fr_l3_3_the_day_is_the_utc_day_whatever_the_session_zone(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        engine, key = committed.engine, f"quota:posts:{committed.workspace_id}"
        async with AsyncSession(engine) as s:
            await s.execute(text("SET LOCAL TIME ZONE 'Asia/Tokyo'"))
            assert await rate_limit().take_daily(s, key, 5) is True
            assert await rate_limit().daily_count(s, key) == 1
            await s.commit()
        (row,) = await rows(
            engine,
            "SELECT (window_start AT TIME ZONE 'UTC')::time AS utc_time,"
            " window_start <= now() AND now() < window_start + interval '1 day' AS today"
            " FROM rate_limits WHERE key = :k",
            k=key,
        )
        assert str(row["utc_time"]) == "00:00:00"
        assert row["today"] is True

        await a_day_later(engine, key)
        async with AsyncSession(engine) as s:
            await s.execute(text("SET LOCAL TIME ZONE 'Asia/Tokyo'"))
            assert await rate_limit().daily_count(s, key) == 0
            await s.rollback()

    async def test_fr_l3_3_daily_count_reads_without_writing(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        key = f"quota:posts:{committed.workspace_id}"
        async with AsyncSession(committed.engine) as s:
            assert await rate_limit().daily_count(s, key) == 0
        assert await counter(committed.engine, key) is None

    async def test_fr_l3_4_a_concurrent_take_waits_for_the_row_lock(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        engine, key = committed.engine, f"quota:posts:{committed.workspace_id}"
        for _ in range(2):  # count = limit - 1
            assert await take(engine, key, 3) is True
        async with AsyncSession(engine) as a:
            assert await rate_limit().take_daily(a, key, 3) is True  # not committed yet
            b = asyncio.create_task(take(engine, key, 3))
            await wait_until(lambda: lock_waiter(engine))
            assert not b.done()
            await a.commit()
        assert await asyncio.wait_for(b, 10) is False
        assert await counter(engine, key) == 3

    async def test_fr_l3_4_two_concurrent_charges_at_limit_minus_one_give_one_success(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        ws, engine = committed.workspace_id, committed.engine
        for _ in range(2):
            await charge(engine, ws, "posts", 3)
        results = await asyncio.gather(
            charge(engine, ws, "posts", 3), charge(engine, ws, "posts", 3), return_exceptions=True
        )
        failures = [r for r in results if isinstance(r, BaseException)]
        assert len(failures) == 1
        assert isinstance(failures[0], app_error_cls())
        assert failures[0].code == "quota_exceeded"
        assert await counter(engine, f"quota:posts:{ws}") == 3

    async def test_fr_l3_5_charge_at_the_cap_raises_quota_exceeded(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        ws, engine = committed.workspace_id, committed.engine
        other = uuid.uuid4()
        workspaces.append(other)
        await charge(engine, ws, "posts", 2)
        await charge(engine, ws, "posts", 2)
        with structlog.testing.capture_logs() as logs:
            err = await quota_error(charge(engine, ws, "posts", 2))
        assert (err.code, err.status) == ("quota_exceeded", 429)
        assert err.details == {"kind": "posts", "limit": 2}
        assert "2" in err.message
        assert "00:00 UTC" in err.message
        refused = [e for e in logs if e["event"] == "quota_exceeded"]
        assert len(refused) == 1
        assert str(refused[0]["workspace_id"]) == str(ws)
        assert (refused[0]["kind"], refused[0]["limit"]) == ("posts", 2)

        await charge(engine, other, "posts", 2)  # another workspace is not affected
        assert await counter(engine, f"quota:posts:{other}") == 1
        assert await counter(engine, f"quota:posts:{ws}") == 2

    async def test_fr_l3_5_charge_commits_on_its_own(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        await charge(committed.engine, committed.workspace_id, "requests", 5)
        assert await counter(committed.engine, f"quota:requests:{committed.workspace_id}") == 1

    async def test_fr_l3_12_renders_are_their_own_kind(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        ws, engine = committed.workspace_id, committed.engine
        await charge(engine, ws, "renders", 1)
        err = await quota_error(charge(engine, ws, "renders", 1))
        assert err.code == "quota_exceeded"
        assert err.details["kind"] == "renders"
        assert await counter(engine, f"quota:renders:{ws}") == 1
        assert await counter(engine, f"quota:posts:{ws}") is None


@pytest.fixture
async def env(committed: Committed) -> AsyncIterator[Env]:
    app = make_app()

    async def override() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(committed.engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[importlib.import_module("app.db.session").get_db] = override
    async with client_for(app) as client:
        client.base_url = httpx.URL("https://test")
        brand_id = await make_brand(committed.engine, committed.workspace_id, HOME)
        yield Env(committed, client, await committed.sign_in("editor"), brand_id)


@pytest.fixture
def rig(committed: Committed, tmp_path: Path) -> Rig:
    return Rig(committed, tmp_path)


async def usage_for_job(env: Env, job_id: uuid.UUID) -> int:
    n: int = await scalar(
        env.c.engine, "SELECT count(*) FROM usage_records WHERE job_id = :j", j=job_id
    )
    return n


class TestFR_L3_Posts:
    async def test_fr_l3_6_second_generation_over_the_cap_dies_with_quota_exceeded(
        self,
        env: Env,
        rig: Rig,
        workspaces: list[uuid.UUID],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        caps(monkeypatch, 1)
        await env.ready()
        first_slot, second_slot = await add_slot(env, days=3), await add_slot(env, days=4)
        first = await go(env, rig, first_slot)
        key = f"quota:posts:{env.c.workspace_id}"
        assert await counter(env.c.engine, key) == 1

        r = await post_slot(env, second_slot)
        assert r.status_code == 202, r.text  # the route does not check the cap
        second_id = uuid.UUID(r.json()["job_id"])
        await run_worker(env, rig)  # Worker.run_once: only this job is claimable

        second = await job_row(env.c.engine, second_id)
        assert second["status"] == "dead"
        assert second["error"]["code"] == "quota_exceeded"
        assert second["attempts"] == 1
        assert await usage_for_job(env, second_id) == 0
        assert (
            await scalar(
                env.c.engine, "SELECT count(*) FROM posts WHERE slot_id = :s", s=second_slot
            )
            == 0
        )
        assert await counter(env.c.engine, key) == 1

        # NFR-R1: the first job run again finds its post and is not charged again.
        await sql(
            env.c.engine,
            "UPDATE jobs SET status = 'queued', attempts = 0, locked_by = NULL,"
            " locked_until = NULL WHERE id = :i",
            i=first["id"],
        )
        await run_worker(env, rig)
        assert (await job_row(env.c.engine, first["id"]))["status"] == "succeeded"
        assert await counter(env.c.engine, key) == 1

    async def test_fr_l3_7_a_rejected_post_stays_rejected_and_retry_recovers(
        self,
        env: Env,
        rig: Rig,
        workspaces: list[uuid.UUID],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        caps(monkeypatch, 1)
        await ready(env)
        post = await with_photo(env, rig)
        await charge(env.c.engine, env.c.workspace_id, "posts", 1)  # the cap is reached
        before = await variant(env, post)

        r = await reject(env, post)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "rejected"
        regen = job_of_post(r)
        row = await run_regeneration(env, rig, regen)
        assert row["status"] == "dead"
        assert row["error"]["code"] == "quota_exceeded"
        assert (await post_row(env, post))["status"] == "rejected"
        assert await variant(env, post) == before

        await a_day_later(env.c.engine, f"quota:posts:{env.c.workspace_id}")
        new = job_of(await retry(env, post))
        assert new != regen
        row = await run_regeneration(env, rig, new)
        assert row["status"] == "succeeded", row["error"]
        assert (await post_row(env, post))["status"] == "needs_review"


async def run_regeneration(env: Env, rig: Rig, job_id: uuid.UUID) -> dict[str, Any]:
    # Only the job under test may be claimable (lessons, 013).
    await sql(
        env.c.engine,
        "UPDATE jobs SET status = 'succeeded' WHERE status = 'queued' AND id <> :i",
        i=job_id,
    )
    regeneration = importlib.import_module("app.workers.handlers.post_regeneration")
    async with Net().client() as http:
        worker = make_worker(
            env.c.engine,
            handlers={
                "post_regeneration": partial(
                    regeneration.run, registry=rig.registry, storage=rig.storage, client=http
                )
            },
        )
        assert await worker.run_once() is True
    return await job_row(env.c.engine, job_id)


def text_registry(
    engine: AsyncEngine, script: tuple[Any, ...] = (), *, per_day: int, fallback: Any = None
) -> tuple[Any, list[str], list[str]]:
    """A registry on a fake whose complete_json is a plain function that records each call, so a
    refused charge shows as a call that never happened. Returns (registry, primary calls,
    fallback calls)."""
    mod = registry_mod()
    fake = importlib.import_module("app.providers.text.fake")
    primary, secondary = fake.FakeTextProvider(list(script)), fake.FakeTextProvider([OK])
    seen: dict[str, list[str]] = {"primary": [], "fallback": []}

    def wrap(provider: Any, who: str) -> None:
        original = provider.complete_json

        def counting(**kw: Any) -> Any:
            seen[who].append(kw["model"])
            return original(**kw)

        provider.complete_json = counting

    wrap(primary, "primary")
    wrap(secondary, "fallback")
    providers = {"fake": primary, "openai": secondary}
    registry = mod.ProviderRegistry(
        engine,
        text_providers=providers,
        default=mod.Route("fake", "fake"),
        fallback=mod.Route("openai", "gpt-4o-mini") if fallback else None,
        requests_per_day=per_day,
    )
    return registry, seen["primary"], seen["fallback"]


async def structured(registry: Any, ws: uuid.UUID) -> Any:
    return await registry.structured(Dish, workspace_id=ws, system="s", prompt="p")


async def usage_count(engine: AsyncEngine, ws: uuid.UUID) -> int:
    n: int = await scalar(
        engine, "SELECT count(*) FROM usage_records WHERE workspace_id = :w", w=ws
    )
    return n


class TestFR_L3_Requests:
    async def test_fr_l3_8_third_text_call_is_refused_before_a_coroutine_is_built(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        ws = committed.workspace_id
        registry, calls, _ = text_registry(committed.engine, (OK, OK, OK), per_day=2)
        assert (await structured(registry, ws)).name == "Nori"
        assert (await structured(registry, ws)).name == "Nori"
        err = await quota_error(structured(registry, ws))
        assert (err.code, err.status) == ("quota_exceeded", 429)
        assert err.details == {"kind": "requests", "limit": 2}
        assert len(calls) == 2
        assert await usage_count(committed.engine, ws) == 2
        assert await counter(committed.engine, f"quota:requests:{ws}") == 2

    async def test_fr_l3_8_an_invalid_output_retry_counts_as_a_second_request(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        ws = committed.workspace_id
        registry, calls, _ = text_registry(committed.engine, ("not json", OK), per_day=1)
        err = await quota_error(structured(registry, ws))
        assert err.code == "quota_exceeded"  # not provider_invalid_output
        assert len(calls) == 1
        assert await usage_count(committed.engine, ws) == 1

        registry, calls, _ = text_registry(committed.engine, ("not json", OK), per_day=100)
        assert (await structured(registry, ws)).name == "Nori"
        assert len(calls) == 2
        assert await counter(committed.engine, f"quota:requests:{ws}") == 3

    async def test_fr_l3_8_the_cap_on_the_fallback_is_quota_exceeded_not_provider_error(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        ws = committed.workspace_id
        registry, calls, fallback_calls = text_registry(
            committed.engine, (provider_error(),), per_day=1, fallback=True
        )
        err = await quota_error(structured(registry, ws))
        assert (err.code, err.status) == ("quota_exceeded", 429)
        assert len(calls) == 1
        assert fallback_calls == []
        rowset = await rows(
            committed.engine, "SELECT error FROM usage_records WHERE workspace_id = :w", w=ws
        )
        assert [r["error"] for r in rowset] == ["http_500"]  # the primary's own failure only

    async def test_fr_l3_8_every_text_attempt_is_charged_including_the_fallback(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        ws = committed.workspace_id
        registry, calls, fallback_calls = text_registry(
            committed.engine, (provider_error(),), per_day=10, fallback=True
        )
        assert (await structured(registry, ws)).name == "Nori"
        assert (len(calls), len(fallback_calls)) == (1, 1)
        assert await counter(committed.engine, f"quota:requests:{ws}") == 2


def image_registry(
    engine: AsyncEngine, *, per_day: int, workspace_limit: int = 1, provider_limit: int = 1
) -> tuple[Any, list[dict[str, Any]], Any]:
    mod = registry_mod()
    provider = importlib.import_module("app.providers.image.fake").FakeImageProvider()
    moderation = importlib.import_module("app.providers.moderation.fake").FakeModerationProvider()
    calls: list[dict[str, Any]] = []
    original = provider.generate

    def counting(**kw: Any) -> Any:
        calls.append(kw)
        return original(**kw)

    provider.generate = counting
    registry = mod.ProviderRegistry(
        engine,
        text_providers={},
        default=mod.Route("fake", "fake"),
        image_providers={"fake": provider},
        image_route=mod.Route("fake", "fake"),
        moderation=moderation,
        image_workspace_limit=workspace_limit,
        image_provider_limit=provider_limit,
        requests_per_day=per_day,
    )
    return registry, calls, moderation


async def advisory_locks(engine: AsyncEngine) -> int:
    async with engine.connect() as conn:
        n = await conn.scalar(
            text(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND database ="
                " (SELECT oid FROM pg_database WHERE datname = current_database())"
            )
        )
    return int(n or 0)


class TestFR_L3_Images:
    async def test_fr_l3_9_a_refused_image_call_invokes_nothing_and_frees_its_slots(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        ws, engine = committed.workspace_id, committed.engine
        key = f"quota:requests:{ws}"
        prompt_spec = importlib.import_module("app.providers.image.base").PromptSpec
        registry, calls, _ = image_registry(engine, per_day=1)

        await registry.images(prompt_spec(subject="Ramen bowl"), workspace_id=ws)
        assert len(calls) == 1
        err = await quota_error(registry.images(prompt_spec(subject="Ramen bowl"), workspace_id=ws))
        assert (err.code, err.status) == ("quota_exceeded", 429)
        assert len(calls) == 1
        assert await usage_count(engine, ws) == 1
        assert await advisory_locks(engine) == 0

        await a_day_later(engine, key)
        async with asyncio.timeout(5):  # the single workspace slot was released
            await registry.images(prompt_spec(subject="Ramen bowl"), workspace_id=ws)
        assert len(calls) == 2
        assert await advisory_locks(engine) == 0

    async def test_fr_l3_9_moderation_is_not_counted(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        ws, engine = committed.workspace_id, committed.engine
        key = f"quota:requests:{ws}"
        registry, _, moderation = image_registry(engine, per_day=5)
        await charge(engine, ws, "requests", 5)
        before = await counter(engine, key)
        await registry.moderate(text="a bowl of ramen")
        assert len(moderation.calls) == 1
        assert await counter(engine, key) == before == 1


class TestFR_L3_Gate:
    async def test_fr_l3_10_the_gate_re_raises_quota_exceeded(self, committed: Committed) -> None:
        reg = gate_registry(committed)

        async def over_cap(*args: Any, **kwargs: Any) -> Any:
            raise app_error_cls()("quota_exceeded", 429, "Daily limit.", {"kind": "requests"})

        reg.structured = over_cap
        with pytest.raises(app_error_cls()) as caught:
            await gate_run(committed, "The best in town ramen", reg=reg)
        assert caught.value.code == "quota_exceeded"

    async def test_fr_l3_10_any_other_app_error_is_still_a_claims_check_flag(
        self, committed: Committed
    ) -> None:
        reg = gate_registry(committed)

        async def broken(*args: Any, **kwargs: Any) -> Any:
            raise app_error_cls()("provider_error", 502, "The text provider failed.")

        reg.structured = broken
        flags = await gate_run(committed, "The best in town ramen", reg=reg)
        assert [f.key for f in flags].count("warn:claims_check_failed") == 1


def log_events(out: str, name: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for raw in out.splitlines():
        try:
            parsed = json.loads(raw)
        except ValueError:
            continue
        if isinstance(parsed, dict) and parsed.get("event") == name:
            found.append(parsed)
    return found


class TestFR_L3_NoRetry:
    async def run_failing(
        self, committed: Committed, exc: Exception | None, *, cancel: bool = False
    ) -> dict[str, Any]:
        """One job with max_attempts=5 whose handler raises `exc`, after one run_once."""
        job_id = await add_job(committed.engine, committed.workspace_id, "failing", max_attempts=5)

        async def handler(ctx: Any, payload: dict[str, Any]) -> None:
            if cancel:
                await sql(
                    committed.engine,
                    "UPDATE jobs SET cancel_requested = true WHERE id = :i",
                    i=ctx.job_id,
                )
            assert exc is not None
            raise exc

        worker = make_worker(committed.engine, handlers={"failing": handler})
        assert await worker.run_once() is True
        return await job_row(committed.engine, job_id)

    async def test_fr_l3_11_a_quota_exceeded_job_is_dead_after_one_run(
        self, committed: Committed, capsys: pytest.CaptureFixture[str]
    ) -> None:
        row = await self.run_failing(
            committed, app_error_cls()("quota_exceeded", 429, "Daily limit reached.")
        )
        assert row["status"] == "dead"
        assert row["attempts"] == 1
        assert row["error"] == {"code": "quota_exceeded", "message": "Daily limit reached."}
        (dead,) = log_events(capsys.readouterr().out, "job_dead")
        assert dead["error_code"] == "quota_exceeded"

    async def test_fr_l3_11_any_other_app_error_is_retried(self, committed: Committed) -> None:
        row = await self.run_failing(
            committed, app_error_cls()("provider_error", 502, "The text provider failed.")
        )
        assert row["status"] == "queued"
        assert row["attempts"] == 1
        assert row["error"]["code"] == "provider_error"

    async def test_fr_l3_11_a_cancel_request_wins_over_the_dead_state(
        self, committed: Committed
    ) -> None:
        row = await self.run_failing(
            committed, app_error_cls()("quota_exceeded", 429, "Daily limit reached."), cancel=True
        )
        assert row["status"] == "cancelled"

    async def test_fr_l3_11_fail_without_retry_goes_straight_to_dead(
        self, committed: Committed
    ) -> None:
        queue = importlib.import_module("app.workers.queue")
        job_id = await add_job(committed.engine, committed.workspace_id, "noop", max_attempts=5)
        q = queue.JobQueue(committed.engine, "w1", 60)
        job = await q.claim()
        assert job is not None
        assert await q.fail(job, {"code": "x", "message": "y"}, retry=False) == "dead"
        assert (await job_row(committed.engine, job_id))["status"] == "dead"


class TestFR_L3_PerWorkspace:
    async def test_fr_l3_8_a_call_for_one_workspace_is_not_charged_to_another(
        self, committed: Committed, workspaces: list[uuid.UUID]
    ) -> None:
        # A real workspace: the UsageRecord of the call has a workspace FK.
        other = uuid.uuid4()
        await sql(
            committed.engine, "INSERT INTO workspaces (id, name) VALUES (:i, 'Other')", i=other
        )
        workspaces.append(other)
        try:
            registry, calls, _ = text_registry(committed.engine, (OK, OK), per_day=1)
            await structured(registry, committed.workspace_id)
            await structured(registry, other)
            assert len(calls) == 2
            assert await counter(committed.engine, f"quota:requests:{other}") == 1
        finally:
            await sql(committed.engine, "DELETE FROM workspaces WHERE id = :i", i=other)
