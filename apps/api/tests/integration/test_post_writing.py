"""Writing posts for upcoming calendar slots (FR-E1, FR-D4): the scheduler tick's fifth step,
`post_generation.schedule`, and `POST /v1/brands/{brand_id}/posts/generate`."""

import asyncio
import importlib
import uuid
from collections import Counter
from collections.abc import Iterator
from datetime import timedelta
from functools import partial
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from tests.conftest import Committed
from tests.helpers import add_job, as_, job_row, make_worker, sql
from tests.integration.test_calendar import Env, registry_for, rows, scalar
from tests.integration.test_crawl_job import HOME, make_brand, other_workspace
from tests.integration.test_post_generation import Rig, add_post, env, rig, run_worker
from tests.integration.test_publishing import PLATFORMS, fake_publisher

__all__ = ["env", "rig"]  # fixtures shared with test_post_generation

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


def pg() -> Any:
    return importlib.import_module("app.services.post_generation")


@pytest.fixture(autouse=True)
async def isolate(committed: Committed) -> None:
    """The tick sees the whole database: only this test's jobs may be queued or running."""
    await sql(
        committed.engine,
        "UPDATE jobs SET status = 'succeeded' WHERE status IN ('queued', 'running')",
    )


@pytest.fixture
def cap() -> Iterator[Any]:
    """cap(n) sets CAP_POSTS_PER_DAY for the test."""
    get_settings = importlib.import_module("app.core.settings").get_settings
    patch = pytest.MonkeyPatch()

    def set_cap(n: int) -> None:
        patch.setenv("CAP_POSTS_PER_DAY", str(n))
        get_settings.cache_clear()

    yield set_cap
    patch.undo()
    get_settings.cache_clear()


async def tick(engine: AsyncEngine) -> dict[str, int]:
    scheduler = importlib.import_module("app.workers.scheduler")
    publishers = {p: fake_publisher() for p in PLATFORMS}
    result: dict[str, int] = await asyncio.wait_for(
        scheduler.tick(engine, publishers=publishers), 20
    )
    return result


async def mkslot(
    engine: AsyncEngine,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    offset: timedelta,
    platform: str = "instagram",
) -> uuid.UUID:
    """A slot at the database's now() plus `offset`."""
    db_now = await scalar(engine, "SELECT now()")
    slot = importlib.import_module("app.domain.calendar").CalendarSlot(
        workspace_id=workspace_id,
        brand_id=brand_id,
        platform=platform,
        starts_at=db_now + offset,
        pillar="Menu hero",
        format="image",
        idea="Tonkotsu, 18 hours in the pot",
        why_now="First cold week",
        cites_kind="season",
        cites_label="winter",
    )
    async with AsyncSession(engine, expire_on_commit=False) as s:
        s.add(slot)
        await s.commit()
    return uuid.UUID(str(slot.id))


async def today(engine: AsyncEngine) -> str:
    d: str = await scalar(engine, "SELECT to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD')")
    return d


async def key_of(engine: AsyncEngine, slot_id: uuid.UUID) -> str:
    return f"post_generation:{slot_id}:{await today(engine)}"


async def jobs_of(engine: AsyncEngine, workspace_id: uuid.UUID) -> list[dict[str, Any]]:
    return await rows(
        engine,
        "SELECT * FROM jobs WHERE workspace_id = :w AND type = 'post_generation'"
        " ORDER BY created_at, id",
        w=workspace_id,
    )


async def slot_ids(engine: AsyncEngine, workspace_id: uuid.UUID) -> list[str]:
    return [j["payload"]["slot_id"] for j in await jobs_of(engine, workspace_id)]


async def total_jobs(engine: AsyncEngine) -> int:
    n: int = await scalar(engine, "SELECT count(*) FROM jobs WHERE type = 'post_generation'")
    return n


async def charge(engine: AsyncEngine, workspace_id: uuid.UUID, times: int, limit: int) -> None:
    rate_limit = importlib.import_module("app.services.rate_limit")
    async with AsyncSession(engine) as s:
        for _ in range(times):
            assert await rate_limit.take_daily(s, f"quota:posts:{workspace_id}", limit)
        await s.commit()


async def charged(engine: AsyncEngine, workspace_id: uuid.UUID) -> int:
    q = "SELECT coalesce(sum(count), 0) FROM rate_limits WHERE key = :k"
    n: int = await scalar(engine, q, k=f"quota:posts:{workspace_id}")
    return n


async def room(engine: AsyncEngine, workspace_id: uuid.UUID) -> int:
    async with AsyncSession(engine) as s:
        n: int = await pg().room(s, workspace_id)
    return n


async def request_all(engine: AsyncEngine, workspace_id: uuid.UUID, brand_id: uuid.UUID) -> Any:
    async with AsyncSession(engine) as s:
        return await pg().request_all(s, workspace_id, brand_id)


async def kill(engine: AsyncEngine, job_id: uuid.UUID) -> None:
    await sql(engine, "UPDATE jobs SET status = 'dead' WHERE id = :i", i=job_id)


class TestFR_E1:
    async def test_fr_e1_1_tick_queues_open_slots_inside_8_days(
        self, env: Env, committed: Committed
    ) -> None:
        await env.ready()
        e, ws, brand = committed.engine, committed.workspace_id, env.brand_id
        soon = await mkslot(e, ws, brand, HOUR)
        edge = await mkslot(e, ws, brand, 8 * DAY)
        cancelling = await mkslot(e, ws, brand, 2 * DAY)
        cancelled = await add_job(e, ws, "post_generation", {"slot_id": str(cancelling)})
        await sql(e, "UPDATE jobs SET cancel_requested = true WHERE id = :i", i=cancelled)
        beyond = await mkslot(e, ws, brand, 8 * DAY + HOUR)
        past = await mkslot(e, ws, brand, -HOUR)
        written = await mkslot(e, ws, brand, 3 * DAY)
        await add_post(env, written)
        requested = await mkslot(e, ws, brand, 4 * DAY)
        async with AsyncSession(e) as s:
            await pg().request(s, ws, requested)
        running = await mkslot(e, ws, brand, 5 * DAY)
        running_job = await add_job(e, ws, "post_generation", {"slot_id": str(running)})
        await sql(e, "UPDATE jobs SET status = 'running' WHERE id = :i", i=running_job)

        before = await total_jobs(e)
        result = await tick(e)

        keyed = [j for j in await jobs_of(e, ws) if j["dedupe_key"] is not None]
        assert result["post_jobs"] == await total_jobs(e) - before == 3
        assert {j["payload"]["slot_id"] for j in keyed} == {
            str(s) for s in (soon, edge, cancelling)
        }
        for j in keyed:
            assert j["max_attempts"] == 1
            assert j["dedupe_key"] == await key_of(e, uuid.UUID(j["payload"]["slot_id"]))
        ids = Counter(await slot_ids(e, ws))
        assert (ids[str(beyond)], ids[str(past)], ids[str(written)]) == (0, 0, 0)
        assert (ids[str(requested)], ids[str(running)]) == (1, 1)

    async def test_fr_e1_2_a_second_tick_adds_nothing_and_a_new_day_retries(
        self, env: Env, committed: Committed
    ) -> None:
        await env.ready()
        e, ws = committed.engine, committed.workspace_id
        slot = await mkslot(e, ws, env.brand_id, 2 * DAY)
        assert (await tick(e))["post_jobs"] == 1
        (job,) = await jobs_of(e, ws)
        assert (await tick(e))["post_jobs"] == 0
        await kill(e, job["id"])
        assert (await tick(e))["post_jobs"] == 0  # a dead job with today's key blocks the tick
        await sql(
            e,
            "UPDATE jobs SET dedupe_key = 'post_generation:' || :s || ':' ||"
            " to_char((now() AT TIME ZONE 'UTC') - interval '1 day', 'YYYY-MM-DD')"
            " WHERE id = :i",
            s=str(slot),
            i=job["id"],
        )
        assert (await tick(e))["post_jobs"] == 1
        assert len(await jobs_of(e, ws)) == 2
        assert (await tick(e))["post_jobs"] == 0

    async def test_fr_e1_2_a_route_job_that_died_today_is_queued_once_by_the_tick(
        self, env: Env, committed: Committed
    ) -> None:
        await env.ready()
        e, ws = committed.engine, committed.workspace_id
        slot = await mkslot(e, ws, env.brand_id, 2 * DAY)
        async with AsyncSession(e, expire_on_commit=False) as s:
            routed = await pg().request(s, ws, slot)
        await kill(e, routed.id)
        assert (await tick(e))["post_jobs"] == 1
        keyed = [j for j in await jobs_of(e, ws) if j["dedupe_key"]]
        assert [j["dedupe_key"] for j in keyed] == [await key_of(e, slot)]
        assert (await tick(e))["post_jobs"] == 0

    async def test_fr_e1_3_the_cap_holds_without_charging(
        self, env: Env, committed: Committed, cap: Any
    ) -> None:
        await env.ready()
        e, ws = committed.engine, committed.workspace_id
        cap(3)
        await charge(e, ws, 1, 3)
        await add_job(e, ws, "post_regeneration", {"post_id": str(uuid.uuid4()), "version": 1})
        slots = [await mkslot(e, ws, env.brand_id, (i + 1) * HOUR) for i in range(4)]
        assert await room(e, ws) == 1
        assert (await tick(e))["post_jobs"] == 1
        assert await slot_ids(e, ws) == [str(slots[0])]
        assert await charged(e, ws) == 1

    async def test_fr_e1_3_a_cap_row_from_yesterday_gives_full_room(
        self, committed: Committed, cap: Any
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        cap(3)
        await charge(e, ws, 3, 3)
        assert await room(e, ws) == 0
        await sql(
            e,
            "UPDATE rate_limits SET window_start = window_start - interval '1 day' WHERE key = :k",
            k=f"quota:posts:{ws}",
        )
        assert await room(e, ws) == 3

    async def test_fr_e1_4_a_workspace_at_its_cap_does_not_use_up_the_limit(
        self, env: Env, committed: Committed, cap: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        e, a = committed.engine, committed.workspace_id
        cap(1)
        monkeypatch.setattr(pg(), "SCHEDULE_LIMIT", 2)
        await charge(e, a, 1, 1)
        for i in range(3):
            await mkslot(e, a, env.brand_id, (i + 1) * HOUR)
        async with other_workspace(committed) as b:
            brand_b = await make_brand(e, b, HOME)
            later = await mkslot(e, b, brand_b, 5 * HOUR)
            assert (await tick(e))["post_jobs"] == 1
            assert await slot_ids(e, b) == [str(later)]
        assert await jobs_of(e, a) == []

    async def test_fr_e1_4_slots_with_todays_key_do_not_hide_the_next_workspace(
        self, env: Env, committed: Committed
    ) -> None:
        e, a = committed.engine, committed.workspace_id
        queue = importlib.import_module("app.workers.queue").JobQueue
        day = await today(e)
        ids = [await mkslot(e, a, env.brand_id, HOUR + timedelta(minutes=i)) for i in range(101)]
        async with AsyncSession(e) as s:
            for slot in ids:
                await queue.enqueue(
                    s,
                    workspace_id=a,
                    type="post_generation",
                    payload={"slot_id": str(slot)},
                    dedupe_key=f"post_generation:{slot}:{day}",
                    max_attempts=1,
                )
            await s.commit()
        await sql(e, "UPDATE jobs SET status = 'dead' WHERE workspace_id = :w", w=a)
        async with other_workspace(committed) as b:
            brand_b = await make_brand(e, b, HOME)
            fresh = await mkslot(e, b, brand_b, 4 * HOUR)
            assert (await tick(e))["post_jobs"] == 1
            assert await slot_ids(e, b) == [str(fresh)]
        assert len(await jobs_of(e, a)) == 101

    @pytest.mark.parametrize(("limit", "expected"), [(50, 5), (3, 3)])
    async def test_fr_e1_5_two_ticks_at_once_give_one_job_per_slot(
        self, env: Env, committed: Committed, cap: Any, limit: int, expected: int
    ) -> None:
        await env.ready()
        e, ws = committed.engine, committed.workspace_id
        cap(limit)
        for i in range(5):
            await mkslot(e, ws, env.brand_id, (i + 1) * HOUR)
        first, second = await asyncio.gather(pg().schedule(e), pg().schedule(e))
        ids = await slot_ids(e, ws)
        assert first + second == len(ids) == expected
        assert set(Counter(ids).values()) == {1}

    @pytest.mark.parametrize(("limit", "expected"), [(50, 5), (3, 3)])
    async def test_fr_e1_5_a_tick_and_request_all_at_once_give_one_job_per_slot(
        self, env: Env, committed: Committed, cap: Any, limit: int, expected: int
    ) -> None:
        await env.ready()
        e, ws = committed.engine, committed.workspace_id
        cap(limit)
        for i in range(5):
            await mkslot(e, ws, env.brand_id, (i + 1) * HOUR)
        added, out = await asyncio.gather(pg().schedule(e), request_all(e, ws, env.brand_id))
        ids = await slot_ids(e, ws)
        assert added + out.queued == len(ids) == expected
        assert set(Counter(ids).values()) == {1}

    @pytest.mark.parametrize(("limit", "expected"), [(50, 5), (3, 3)])
    async def test_fr_e1_5_two_request_alls_at_once_give_one_job_per_slot(
        self, env: Env, committed: Committed, cap: Any, limit: int, expected: int
    ) -> None:
        await env.ready()
        e, ws = committed.engine, committed.workspace_id
        cap(limit)
        for i in range(5):
            await mkslot(e, ws, env.brand_id, (i + 1) * DAY)
        one, two = await asyncio.gather(
            request_all(e, ws, env.brand_id), request_all(e, ws, env.brand_id)
        )
        ids = await slot_ids(e, ws)
        assert one.queued + two.queued == len(ids) == expected
        assert set(Counter(ids).values()) == {1}

    async def test_fr_e1_6_a_tick_job_writes_the_post_and_charges_the_cap_once(
        self, env: Env, rig: Rig, committed: Committed
    ) -> None:
        await env.ready()
        e, ws = committed.engine, committed.workspace_id
        slot = await mkslot(e, ws, env.brand_id, 2 * DAY)
        assert (await tick(e))["post_jobs"] == 1
        (job,) = await jobs_of(e, ws)
        await run_worker(env, rig)
        done = await job_row(e, job["id"])
        assert done["status"] == "succeeded", done["error"]
        assert done["result"]["outcome"] == "generated"
        (post,) = await rows(e, "SELECT * FROM posts WHERE slot_id = :s", s=slot)
        assert post["status"] == "needs_review"
        assert await charged(e, ws) == 1

    async def test_fr_e1_7_a_job_for_a_replaced_slot_skips_and_the_next_tick_queues_the_new_one(
        self, env: Env, rig: Rig, committed: Committed
    ) -> None:
        await env.ready()
        e, ws = committed.engine, committed.workspace_id
        old = await mkslot(e, ws, env.brand_id, 2 * DAY)
        assert (await tick(e))["post_jobs"] == 1
        (job,) = await jobs_of(e, ws)
        later = "UPDATE jobs SET run_after = now() + interval '1 hour' WHERE id = :i"
        now = "UPDATE jobs SET run_after = now() - interval '1 second' WHERE id = :i"
        # Hold the tick's job back while the calendar is planned again.
        await sql(e, later, i=job["id"])
        assert (await env.generate()).status_code == 202
        await sql(
            e,
            "UPDATE jobs SET status = 'succeeded' WHERE status = 'queued'"
            " AND type NOT IN ('calendar_generation', 'post_generation')",
        )
        calendar = importlib.import_module("app.workers.handlers.calendar_generation")
        registry, _ = registry_for(e)
        worker = make_worker(
            e, handlers={"calendar_generation": partial(calendar.run, registry=registry)}
        )
        assert await worker.run_once() is True
        assert await scalar(e, "SELECT count(*) FROM calendar_slots WHERE id = :i", i=old) == 0

        await sql(e, now, i=job["id"])
        await run_worker(env, rig)
        done = await job_row(e, job["id"])
        assert done["status"] == "succeeded"
        assert done["result"] == {"outcome": "skipped"}
        assert await scalar(e, "SELECT count(*) FROM posts") == 0

        inside = await scalar(
            e,
            "SELECT count(*) FROM calendar_slots WHERE brand_id = :b"
            " AND starts_at > now() AND starts_at <= now() + interval '8 days'",
            b=env.brand_id,
        )
        assert inside >= 1
        assert (await tick(e))["post_jobs"] == inside
        assert Counter(await slot_ids(e, ws))[str(old)] == 1  # only the first, skipped job


async def route(env: Env, token: str | None = None, brand: Any = None) -> Any:
    return await env.client.post(
        f"/v1/brands/{brand or env.brand_id}/posts/generate", headers=as_(token or env.token)
    )


class TestFR_D4:
    async def test_fr_d4_9_queues_one_job_per_open_future_slot(
        self, env: Env, committed: Committed
    ) -> None:
        await env.ready()
        e, ws = committed.engine, committed.workspace_id
        slots = [
            await mkslot(e, ws, env.brand_id, 2 * DAY),
            await mkslot(e, ws, env.brand_id, 9 * DAY),
            await mkslot(e, ws, env.brand_id, 20 * DAY),
        ]
        await add_post(env, await mkslot(e, ws, env.brand_id, 3 * DAY))
        await mkslot(e, ws, env.brand_id, -HOUR)
        other = await make_brand(e, ws, HOME)
        await mkslot(e, ws, other, 2 * DAY)
        r = await route(env)
        assert r.status_code == 202, r.text
        assert r.json() == {"brand_id": str(env.brand_id), "queued": 3, "over_limit": 0}
        jobs = await jobs_of(e, ws)
        assert {j["payload"]["slot_id"] for j in jobs} == {str(s) for s in slots}
        assert len(jobs) == 3
        assert all(j["dedupe_key"] is None and j["max_attempts"] == 1 for j in jobs)
        again = await route(env)
        assert again.status_code == 202
        assert again.json() == {"brand_id": str(env.brand_id), "queued": 0, "over_limit": 0}
        assert len(await jobs_of(e, ws)) == 3

    async def test_fr_d4_10_the_room_limits_the_jobs_to_the_earliest_slots(
        self, env: Env, committed: Committed, cap: Any
    ) -> None:
        await env.ready()
        e, ws = committed.engine, committed.workspace_id
        cap(2)
        slots = [await mkslot(e, ws, env.brand_id, (i + 1) * DAY) for i in range(5)]
        r = await route(env)
        assert r.status_code == 202, r.text
        assert r.json()["queued"] == 2
        assert r.json()["over_limit"] == 3
        assert set(await slot_ids(e, ws)) == {str(s) for s in slots[:2]}

    async def test_fr_d4_10_without_room_nothing_is_queued(
        self, env: Env, committed: Committed, cap: Any
    ) -> None:
        await env.ready()
        e, ws = committed.engine, committed.workspace_id
        cap(2)
        await charge(e, ws, 2, 2)
        for i in range(5):
            await mkslot(e, ws, env.brand_id, (i + 1) * DAY)
        r = await route(env)
        assert r.status_code == 202, r.text
        assert r.json() == {"brand_id": str(env.brand_id), "queued": 0, "over_limit": 5}
        assert await jobs_of(e, ws) == []

    async def test_fr_d4_11_a_slot_whose_tick_job_died_today_is_queued_again(
        self, env: Env, committed: Committed
    ) -> None:
        await env.ready()
        e, ws = committed.engine, committed.workspace_id
        slot = await mkslot(e, ws, env.brand_id, 2 * DAY)
        assert (await tick(e))["post_jobs"] == 1
        (first,) = await jobs_of(e, ws)
        await kill(e, first["id"])
        r = await route(env)
        assert r.status_code == 202, r.text
        assert r.json()["queued"] == 1
        (_, second) = await jobs_of(e, ws)
        assert second["payload"]["slot_id"] == str(slot)
        assert second["dedupe_key"] is None
        assert second["max_attempts"] == 1

    async def test_fr_d4_12_no_saved_strategy_is_409(self, env: Env, committed: Committed) -> None:
        r = await route(env)
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "strategy_not_saved"
        assert await jobs_of(committed.engine, committed.workspace_id) == []

    async def test_fr_d4_12_a_saved_strategy_without_a_profile_is_404(
        self, env: Env, committed: Committed
    ) -> None:
        await env.save_strategy()
        r = await route(env)
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "profile_not_found"
        assert await jobs_of(committed.engine, committed.workspace_id) == []

    async def test_fr_d4_12_a_viewer_gets_403(self, env: Env, committed: Committed) -> None:
        await env.ready()
        await mkslot(committed.engine, committed.workspace_id, env.brand_id, DAY)
        r = await route(env, await committed.sign_in("viewer"))
        assert r.status_code == 403
        assert await jobs_of(committed.engine, committed.workspace_id) == []

    async def test_fr_d4_12_unknown_foreign_and_malformed_brands_are_404(
        self, env: Env, committed: Committed
    ) -> None:
        await env.ready()
        async with other_workspace(committed) as ws:
            foreign = await make_brand(committed.engine, ws, HOME)
            for ident in (foreign, uuid.uuid4(), "not-a-uuid"):
                r = await route(env, brand=ident)
                assert r.status_code == 404
                assert r.json()["error"]["code"] == "brand_not_found"


async def set_auto_write(engine: AsyncEngine, workspace_id: uuid.UUID, on: bool) -> None:
    await sql(engine, "UPDATE workspaces SET auto_write = :o WHERE id = :w", o=on, w=workspace_id)


class TestFR_E1_OffSwitch:
    async def test_fr_e1_s1_a_new_workspace_reads_auto_write_true(
        self, env: Env, committed: Committed
    ) -> None:
        token = await committed.sign_in("owner")
        r = await env.client.get(f"/v1/workspaces/{committed.workspace_id}", headers=as_(token))
        assert r.status_code == 200, r.text
        assert set(r.json()) == {"id", "name", "ai_images", "auto_write", "monthly_budget_usd"}
        assert r.json()["auto_write"] is True

    async def test_fr_e1_s3_a_workspace_with_the_switch_off_is_skipped(
        self, env: Env, committed: Committed
    ) -> None:
        e, a = committed.engine, committed.workspace_id
        slots_a = [await mkslot(e, a, env.brand_id, (i + 1) * HOUR) for i in range(2)]
        await set_auto_write(e, a, False)
        async with other_workspace(committed) as b:
            brand_b = await make_brand(e, b, HOME)
            slot_b = await mkslot(e, b, brand_b, 3 * HOUR)
            assert (await tick(e))["post_jobs"] == 1
            assert await slot_ids(e, b) == [str(slot_b)]
        assert await jobs_of(e, a) == []
        await set_auto_write(e, a, True)
        assert (await tick(e))["post_jobs"] == 2
        assert set(await slot_ids(e, a)) == {str(s) for s in slots_a}

    async def test_fr_e1_s4_turning_it_off_cancels_only_queued_automatic_jobs(
        self, env: Env, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        day = await today(e)

        async def job(workspace: uuid.UUID, keyed: bool, status: str) -> uuid.UUID:
            slot = uuid.uuid4()
            job_id = await add_job(
                e,
                workspace,
                "post_generation",
                {"slot_id": str(slot)},
                dedupe_key=f"post_generation:{slot}:{day}" if keyed else None,
                max_attempts=1,
            )
            await sql(e, "UPDATE jobs SET status = :s WHERE id = :i", s=status, i=job_id)
            return job_id

        queued_tick = await job(ws, True, "queued")
        queued_route = await job(ws, False, "queued")
        running_tick = await job(ws, True, "running")
        async with other_workspace(committed) as other:
            elsewhere = await job(other, True, "queued")
            token = await committed.sign_in("owner")
            r = await env.client.patch(
                f"/v1/workspaces/{ws}", json={"auto_write": False}, headers=as_(token)
            )
            assert r.status_code == 200, r.text
            assert r.json()["auto_write"] is False
            cancelled = await job_row(e, queued_tick)
            assert (cancelled["status"], cancelled["cancel_requested"]) == ("cancelled", True)
            for kept, status in (
                (queued_route, "queued"),
                (running_tick, "running"),
                (elsewhere, "queued"),
            ):
                row = await job_row(e, kept)
                assert (row["status"], row["cancel_requested"]) == (status, False)

    async def test_fr_e1_s3_off_and_on_again_the_same_day_queues_the_cancelled_slots_again(
        self, env: Env, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        slot = await mkslot(e, ws, env.brand_id, 3 * HOUR)
        assert (await tick(e))["post_jobs"] == 1
        (first,) = await jobs_of(e, ws)
        token = await committed.sign_in("owner")
        url = f"/v1/workspaces/{ws}"
        for on in (False, True):
            r = await env.client.patch(url, json={"auto_write": on}, headers=as_(token))
            assert r.status_code == 200, r.text
        cancelled = await job_row(e, first["id"])
        assert (cancelled["status"], cancelled["dedupe_key"]) == ("cancelled", None)
        assert (await tick(e))["post_jobs"] == 1
        (_, again) = await jobs_of(e, ws)
        assert again["payload"]["slot_id"] == str(slot)
        assert again["dedupe_key"] == await key_of(e, slot)
        assert (await tick(e))["post_jobs"] == 0

    async def test_fr_e1_s5_a_switch_turned_off_before_the_workspace_transaction_queues_nothing(
        self, env: Env, committed: Committed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        await mkslot(e, ws, env.brand_id, HOUR)
        original = pg().room

        async def switch_off_then_room(db: AsyncSession, workspace_id: uuid.UUID) -> int:
            await set_auto_write(e, ws, False)
            n: int = await original(db, workspace_id)
            return n

        monkeypatch.setattr(pg(), "room", switch_off_then_room)
        assert (await tick(e))["post_jobs"] == 0
        assert await jobs_of(e, ws) == []

    async def test_fr_e1_s6_write_posts_still_works_with_the_switch_off(
        self, env: Env, committed: Committed
    ) -> None:
        await env.ready()
        e, ws = committed.engine, committed.workspace_id
        await set_auto_write(e, ws, False)
        slots = [await mkslot(e, ws, env.brand_id, (i + 1) * DAY) for i in range(2)]
        r = await route(env)
        assert r.status_code == 202, r.text
        assert r.json() == {"brand_id": str(env.brand_id), "queued": 2, "over_limit": 0}
        assert set(await slot_ids(e, ws)) == {str(s) for s in slots}
