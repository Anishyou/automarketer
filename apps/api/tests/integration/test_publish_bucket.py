"""The per-account publish token bucket (FR-H4): rate_limit.take_bucket and its use by the
publish job over the FakeAggregator. The publishing rig is imported by name from test_publishing
and test_aggregator_publishing (never their Test* classes), so the autouse `isolate` applies."""

import asyncio
import importlib
import uuid
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from structlog.testing import capture_logs

from tests.conftest import Committed
from tests.helpers import job_row, sql
from tests.integration import test_publishing
from tests.integration.test_aggregator_publishing import Agg
from tests.integration.test_publishing import (
    Rig,
    attempts_of,
    claimed,
    make_due,
    one,
    post_row,
    publish_jobs,
    requeue_now,
    set_variant,
    short_links,
)

isolate = test_publishing.isolate
storage = test_publishing.storage

INTERVAL = timedelta(minutes=72)
CAPACITY = 5
URL_TEXT = "Tonkotsu ramen, 18 hours in the pot: https://nori.example/menu/zx7q"


def mod(name: str) -> Any:
    return importlib.import_module(name)


def key_of(brand_id: uuid.UUID, platform: str) -> str:
    return f"publish_bucket:{brand_id}:{platform}"


async def set_bucket(engine: AsyncEngine, key: str, minutes_ahead: int) -> None:
    """The row with window_start = database now + `minutes_ahead` (5 * 72 empties the bucket)."""
    await sql(
        engine,
        "INSERT INTO rate_limits (id, key, window_start, count) "
        "VALUES (gen_random_uuid(), :k, now() + make_interval(mins => :m), 1) "
        "ON CONFLICT (key) DO UPDATE SET window_start = EXCLUDED.window_start",
        k=key,
        m=minutes_ahead,
    )


async def empty(engine: AsyncEngine, brand_id: uuid.UUID, platform: str) -> None:
    await set_bucket(engine, key_of(brand_id, platform), CAPACITY * 72)


async def bucket_row(engine: AsyncEngine, key: str) -> dict[str, Any] | None:
    return await one(engine, "SELECT * FROM rate_limits WHERE key = :k", k=key)


async def seconds_from_now(engine: AsyncEngine, statement: str, **params: Any) -> float:
    row = await one(engine, statement, **params)
    assert row is not None
    return float(row["s"])


async def run_with_url(r: Rig, s: Any, platform: str = "instagram") -> None:
    await set_variant(r.engine, s.variants[platform], text=URL_TEXT, link=None)


class TestFR_H4_Bucket:
    # AC 1
    async def test_fr_h4_1_five_takes_then_a_wait_of_one_interval(
        self, db_session: AsyncSession
    ) -> None:
        take = mod("app.services.rate_limit").take_bucket
        key = f"publish_bucket:{uuid.uuid4()}:instagram"
        for _ in range(CAPACITY):
            assert await take(db_session, key, CAPACITY, INTERVAL) is None
        assert await take(db_session, key, CAPACITY, INTERVAL) == INTERVAL
        count = await db_session.scalar(
            text("SELECT count FROM rate_limits WHERE key = :k"), {"k": key}
        )
        assert count == 1
        await db_session.execute(
            text(
                "UPDATE rate_limits SET window_start = window_start - interval '72 minutes' "
                "WHERE key = :k"
            ),
            {"k": key},
        )
        assert await take(db_session, key, CAPACITY, INTERVAL) is None
        assert await take(db_session, key, CAPACITY, INTERVAL) == INTERVAL

    async def test_fr_h4_2_publish_constants_and_key(self) -> None:
        publishing = mod("app.services.publishing")
        assert publishing.PUBLISH_BUCKET_CAPACITY == CAPACITY
        assert publishing.PUBLISH_BUCKET_INTERVAL == INTERVAL
        brand = uuid.uuid4()
        assert publishing.bucket_key(brand, "facebook") == f"publish_bucket:{brand}:facebook"

    # AC 2
    async def test_fr_h4_2_a_concurrent_take_waits_for_the_first_to_commit(
        self, committed: Committed
    ) -> None:
        take = mod("app.services.rate_limit").take_bucket
        key = f"publish_bucket:{uuid.uuid4()}:instagram"
        await set_bucket(committed.engine, key, 4 * 72)  # four takes made
        async with AsyncSession(committed.engine) as a, AsyncSession(committed.engine) as b:
            assert await take(a, key, CAPACITY, INTERVAL) is None  # the 5th; a stays open
            second = asyncio.create_task(take(b, key, CAPACITY, INTERVAL))
            await asyncio.sleep(0.5)
            assert not second.done()
            await a.commit()
            wait = await asyncio.wait_for(second, 5)
            await b.rollback()
        assert wait is not None
        assert timedelta(0) < wait <= INTERVAL


class TestFR_H4_Publish:
    # AC 3
    async def test_fr_h4_3_an_empty_bucket_defers_without_a_trace(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, job_id = await claimed(r)
        await a.link(s.brand_id)
        await run_with_url(r, s)
        before = (await post_row(r.engine, s.post_id))["publish_recoveries"]
        await empty(r.engine, s.brand_id, "instagram")
        await r.run_once()
        job = await job_row(r.engine, job_id)
        assert (job["status"], job["result"]["outcome"]) == ("succeeded", "deferred")
        assert await attempts_of(r.engine, s.post_id) == []
        assert await short_links(r.engine, s.variants["instagram"]) == []
        assert a.sent() == []
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["publish_job_id"]) == ("scheduled", None)
        assert post["publish_recoveries"] == before
        wait = await seconds_from_now(
            r.engine,
            "SELECT extract(epoch FROM publish_at - now()) AS s FROM posts WHERE id = :i",
            i=s.post_id,
        )
        assert abs(wait - 72 * 60) <= 5
        # an hour on, a token is back: the post goes out with its one short link
        await sql(
            r.engine,
            "UPDATE rate_limits SET window_start = window_start - interval '72 minutes' "
            "WHERE key = :k",
            k=key_of(s.brand_id, "instagram"),
        )
        await make_due(r.engine, s.post_id)
        assert (await r.tick())["claimed"] == 1
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "published"
        assert len(a.sent()) == 1
        assert len(await short_links(r.engine, s.variants["instagram"])) == 1

    # AC 4
    async def test_fr_h4_4_with_another_variant_live_the_post_stays_publishing(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, job_id = await claimed(r, platforms=("instagram", "facebook"))
        await a.link(s.brand_id)
        await empty(r.engine, s.brand_id, "facebook")
        await r.run_once()
        attempts = await attempts_of(r.engine, s.post_id)
        assert [(x["platform"], x["status"]) for x in attempts] == [("instagram", "succeeded")]
        assert (await job_row(r.engine, job_id))["result"]["outcome"] == "deferred"
        post = await post_row(r.engine, s.post_id)
        assert post["status"] == "publishing"
        [new] = [
            j
            for j in await publish_jobs(r.engine, committed.workspace_id)
            if j["status"] == "queued"
        ]
        assert post["publish_job_id"] == new["id"]
        wait = await seconds_from_now(
            r.engine,
            "SELECT extract(epoch FROM run_after - now()) AS s FROM jobs WHERE id = :i",
            i=new["id"],
        )
        assert abs(wait - 72 * 60) <= 5

    # AC 5
    async def test_fr_h4_5_an_in_doubt_resend_waits_with_its_key_and_links(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, job_id = await claimed(r)
        await a.link(s.brand_id)
        await run_with_url(r, s)
        a.fake.fail_after_record.append(httpx.Response(500, text="Internal Server Error"))
        await r.run_once()  # sent, answer lost: attempt 1 in doubt
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert attempt["status"] == "publishing"
        links = await short_links(r.engine, s.variants["instagram"])
        assert len(links) == 1
        recoveries = (await post_row(r.engine, s.post_id))["publish_recoveries"]
        sent = len(a.fake.requests)
        await empty(r.engine, s.brand_id, "instagram")
        await requeue_now(r.engine, job_id)
        await r.run_once()
        assert len(a.fake.requests) == sent
        [again] = await attempts_of(r.engine, s.post_id)
        assert (again["status"], again["attempt_no"], again["idempotency_key"]) == (
            "publishing",
            attempt["attempt_no"],
            attempt["idempotency_key"],
        )
        assert [
            (x["id"], x["code"]) for x in await short_links(r.engine, s.variants["instagram"])
        ] == [(x["id"], x["code"]) for x in links]
        post = await post_row(r.engine, s.post_id)
        assert post["status"] == "publishing"
        assert post["publish_recoveries"] == recoveries
        assert (await job_row(r.engine, job_id))["result"]["outcome"] == "deferred"

    # AC 6
    async def test_fr_h4_6_a_deferral_stops_the_run(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, job_id = await claimed(r, platforms=("instagram", "facebook"))
        await a.link(s.brand_id)
        await empty(r.engine, s.brand_id, "instagram")
        await r.run_once()
        assert (await job_row(r.engine, job_id))["result"]["outcome"] == "deferred"
        assert a.fake.requests == []
        assert await attempts_of(r.engine, s.post_id) == []
        assert await bucket_row(r.engine, key_of(s.brand_id, "facebook")) is None

    # AC 7
    async def test_fr_h4_7_a_refused_variant_takes_no_token(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        flags = [{"level": "block", "code": "no_visual", "message": "m", "match": None}]
        s, _ = await claimed(r, flags=flags)
        await a.link(s.brand_id)
        key = key_of(s.brand_id, "instagram")
        await set_bucket(r.engine, key, 60)
        before = await bucket_row(r.engine, key)
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "failed"
        assert a.fake.requests == []
        assert await bucket_row(r.engine, key) == before

    async def test_fr_h4_7_an_exported_variant_never_touches_the_bucket(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        r.route(linkedin=a.export)  # the rig's default is a FakePublisher, which never exports
        s, _ = await claimed(r, platforms=("linkedin", "instagram"))
        await a.link(s.brand_id, ("instagram",))
        await r.run_once()
        attempts = {x["platform"]: x for x in await attempts_of(r.engine, s.post_id)}
        assert attempts["linkedin"]["export_key"] is not None
        rows = await one(
            r.engine,
            "SELECT count(*) AS n FROM rate_limits WHERE key LIKE :k",
            k=f"publish_bucket:{s.brand_id}:%",
        )
        assert rows is not None
        assert rows["n"] == 1  # Instagram's only
        assert await bucket_row(r.engine, key_of(s.brand_id, "linkedin")) is None

    # AC 8
    async def test_fr_h4_8_a_token_is_taken_and_the_window_moves_one_interval(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, _ = await claimed(r)
        await a.link(s.brand_id)
        key = key_of(s.brand_id, "instagram")
        await set_bucket(r.engine, key, 60)
        before = await bucket_row(r.engine, key)
        assert before is not None
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "published"
        assert len(a.sent()) == 1
        after = await bucket_row(r.engine, key)
        assert after is not None
        assert after["window_start"] - before["window_start"] == INTERVAL
        assert after["count"] == 1

    # AC 9
    async def test_fr_h4_9_a_deferral_logs_exactly_three_values(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage)
        a = Agg(r)
        s, _ = await claimed(r)
        await a.link(s.brand_id)
        await empty(r.engine, s.brand_id, "instagram")
        with capture_logs() as logs:
            await r.run_once()
        [event] = [e for e in logs if e["event"] == "post_publish_deferred"]
        assert set(event) - {"event", "log_level"} == {"post_id", "platform", "wait_seconds"}
        assert event["platform"] == "instagram"
        assert str(event["post_id"]) == str(s.post_id)
        assert type(event["wait_seconds"]) is int
        assert event["wait_seconds"] == 4320
