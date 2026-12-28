"""Metrics pull and the analytics reads (FR-I1, FR-I2, FR-I3, NFR-R1): scheduling at publish time,
the metrics_pull job, MetricSnapshot, the per-post metrics and the brand overview. The publishing
rig is imported from test_publishing (never its Test* classes), so its autouse `isolate` applies.
Click rows are written with SQL so no job 033 module is imported."""

import asyncio
import hashlib
import importlib
import json
import secrets
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import partial
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.testing import capture_logs

from app.core.settings import Settings
from tests.conftest import Committed
from tests.helpers import (
    SeededPost,
    accounts,
    add_job,
    as_,
    client_for,
    job_row,
    make_app,
    make_worker,
    seed_post,
    sql,
)
from tests.integration import test_publishing
from tests.integration.test_publishing import (
    PLATFORMS,
    Rig,
    attempts_of,
    claimed,
    export_publisher,
    fake_publisher,
    leaks,
    one,
    post_row,
    publish_error,
    requeue_now,
)
from tests.unit.test_analytics import NAMES, SPANS

# The fixtures by name: pytest collects them from this module (the autouse isolate included).
isolate = test_publishing.isolate
storage = test_publishing.storage
rig = test_publishing.rig

TZ = "Pacific/Auckland"
NOW = datetime(2026, 3, 1, 23, 30, tzinfo=UTC)  # 2026-03-02 12:30 in Pacific/Auckland
FIELDS = ("impressions", "reach", "likes", "comments", "shares", "saves", "clicks")
FIXED = {"impressions": 100, "reach": 80, "likes": 10, "comments": 2, "shares": 1, "saves": 1}
FIXED_ROW = FIXED | {"clicks": 5}
SNAPSHOT_KEYS = {"horizon", "fetched_at", *FIELDS, "engagements", "engagement_rate"}
SKIPPED = {"outcome": "skipped"}


def mod(name: str) -> Any:
    return importlib.import_module(name)


def calendar() -> Any:
    return mod("app.services.strategy.calendar")


def stamp(value: str) -> datetime:
    return datetime.fromisoformat(value)


async def rows(engine: Any, statement: str, **params: Any) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        result = await conn.execute(text(statement), params)
        return [dict(r._mapping) for r in result]


async def snapshots_of(engine: Any, variant_id: uuid.UUID) -> list[dict[str, Any]]:
    return await rows(
        engine,
        "SELECT * FROM metric_snapshots WHERE post_variant_id = :v ORDER BY id",
        v=variant_id,
    )


async def pull_jobs(engine: Any, workspace_id: uuid.UUID) -> list[dict[str, Any]]:
    return await rows(
        engine,
        "SELECT * FROM jobs WHERE workspace_id = :w AND type = 'metrics_pull' ORDER BY id",
        w=workspace_id,
    )


async def add_attempt(
    engine: Any,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    variant_id: uuid.UUID,
    platform: str,
    *,
    finished_at: datetime | None = None,
    remote_id: str | None = "auto",
    export_key: str | None = None,
    status: str = "succeeded",
    via_aggregator: bool = False,
    attempt_no: int = 1,
) -> uuid.UUID:
    """A written attempt row, with an explicit finished_at (default: two hours ago)."""
    attempt_id = uuid.uuid4()
    if remote_id == "auto":
        remote_id = "fake-post-" + uuid.uuid4().hex[:16]
    await sql(
        engine,
        "INSERT INTO publish_attempts (id, workspace_id, post_id, post_variant_id, platform, "
        "attempt_no, round, idempotency_key, status, remote_id, export_key, finished_at, "
        "via_aggregator) VALUES (:id, :w, :p, :v, :pl, :n, 1, :k, :st, :rid, :ek, :fin, :via)",
        id=attempt_id,
        w=workspace_id,
        p=post_id,
        v=variant_id,
        pl=platform,
        n=attempt_no,
        k=f"{variant_id}:{attempt_no}",
        st=status,
        rid=remote_id,
        ek=export_key,
        fin=finished_at or datetime.now(UTC) - timedelta(hours=2),
        via=via_aggregator,
    )
    return attempt_id


async def add_snapshot(
    engine: Any,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    variant_id: uuid.UUID,
    platform: str,
    horizon: str,
    *,
    at: datetime | None = None,
    **values: int | None,
) -> None:
    given = {f: None for f in FIELDS} | values
    await sql(
        engine,
        "INSERT INTO metric_snapshots (id, workspace_id, post_id, post_variant_id, platform, "
        "horizon, impressions, reach, likes, comments, shares, saves, clicks, created_at) "
        "VALUES (gen_random_uuid(), :w, :p, :v, :pl, :h, :impressions, :reach, :likes, "
        ":comments, :shares, :saves, :clicks, COALESCE(CAST(:at AS timestamptz), now()))",
        w=workspace_id,
        p=post_id,
        v=variant_id,
        pl=platform,
        h=horizon,
        at=at,
        **given,
    )


@dataclass
class Posted:
    brand_id: uuid.UUID
    post_id: uuid.UUID
    variants: dict[str, uuid.UUID]


async def add_brand(engine: Any, workspace_id: uuid.UUID, tz: str = TZ) -> uuid.UUID:
    brand = mod("app.domain.brands").Brand(workspace_id=workspace_id, website_url=None, timezone=tz)
    async with AsyncSession(engine, expire_on_commit=False) as s:
        s.add(brand)
        await s.commit()
    return uuid.UUID(str(brand.id))


async def add_post(
    engine: Any,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    platforms: tuple[str, ...] = ("instagram",),
    status: str = "published",
) -> Posted:
    cal, posts = mod("app.domain.calendar"), mod("app.domain.posts")
    async with AsyncSession(engine, expire_on_commit=False) as s:
        slot = cal.CalendarSlot(
            workspace_id=workspace_id,
            brand_id=brand_id,
            platform=platforms[0],
            starts_at=datetime(2026, 3, 1, 10, tzinfo=UTC),
            pillar="Menu hero",
            format="image",
            idea="Tonkotsu, 18 hours in the pot",
            why_now="First cold week",
            cites_kind="season",
            cites_label="winter",
        )
        s.add(slot)
        await s.flush()
        post = posts.Post(
            workspace_id=workspace_id, brand_id=brand_id, slot_id=slot.id, status=status
        )
        s.add(post)
        await s.flush()
        variants: dict[str, uuid.UUID] = {}
        for platform in platforms:
            v = posts.PostVariant(
                workspace_id=workspace_id,
                post_id=post.id,
                platform=platform,
                text="Tonkotsu ramen: 18 hours in the pot.",
                hashtags=["ramen"],
                alt_text="A bowl of tonkotsu ramen",
                first_comment=None,
                link=None,
                language="en",
                visual_source="none",
                asset_id=None,
                ai_generated=False,
                visual_reason="None",
                review_flags=[],
            )
            s.add(v)
            await s.flush()
            variants[platform] = uuid.UUID(str(v.id))
        await s.commit()
    return Posted(brand_id, uuid.UUID(str(post.id)), variants)


async def live(
    engine: Any,
    ws: uuid.UUID,
    p: Posted,
    platform: str,
    finished_at: datetime,
    **attempt: Any,
) -> uuid.UUID:
    return await add_attempt(
        engine, ws, p.post_id, p.variants[platform], platform, finished_at=finished_at, **attempt
    )


async def add_clicks(
    engine: Any, ws: uuid.UUID, p: Posted, platform: str, at: datetime, n: int = 1
) -> None:
    link_id, code = uuid.uuid4(), secrets.token_urlsafe(6)
    await sql(
        engine,
        "INSERT INTO short_links (id, workspace_id, brand_id, post_id, post_variant_id, platform, "
        "code, url_hash, short_url, target_url) VALUES (:i, :w, :b, :p, :v, :pl, :c, :h, :s, :t)",
        i=link_id,
        w=ws,
        b=p.brand_id,
        p=p.post_id,
        v=p.variants[platform],
        pl=platform,
        c=code,
        h=hashlib.sha256(code.encode()).hexdigest(),
        s=f"http://localhost:5110/l/{code}",
        t="https://ex.com/a",
    )
    for _ in range(n):
        await sql(
            engine,
            "INSERT INTO link_clicks (id, workspace_id, short_link_id, brand_id, post_id, "
            "post_variant_id, platform, ua_class, referrer_host, created_at) "
            "VALUES (gen_random_uuid(), :w, :i, :b, :p, :v, :pl, 'mobile', NULL, :at)",
            w=ws,
            i=link_id,
            b=p.brand_id,
            p=p.post_id,
            v=p.variants[platform],
            pl=platform,
            at=at,
        )


class Probe:
    """A publisher around a FakePublisher that records every fetch_metrics call, runs `hook`
    during one, and can raise `error` or answer None instead."""

    supports_idempotency = True
    publishes_ahead = False

    def __init__(
        self,
        *,
        hook: Callable[[], Awaitable[None]] | None = None,
        error: Exception | None = None,
        none: bool = False,
    ) -> None:
        self.inner = fake_publisher()
        self.hook, self.error, self.none = hook, error, none
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def validate(self, spec: Any) -> list[str]:
        issues: list[str] = await self.inner.validate(spec)
        return issues

    async def publish(self, spec: Any, idempotency_key: str) -> Any:
        return await self.inner.publish(spec, idempotency_key)

    async def fetch_metrics(self, remote_id: str, **kwargs: Any) -> Any:
        self.calls.append((remote_id, kwargs))
        if self.hook is not None:
            await self.hook()
        if self.error is not None:
            raise self.error
        if self.none:
            return None
        return await self.inner.fetch_metrics(remote_id, **kwargs)


def pull_handler(r: Rig, publishers: Any = None) -> Any:
    run = mod("app.workers.handlers.metrics_pull").run
    return partial(run, publishers=publishers or r.routes, storage=r.storage)


def payload(attempt_id: uuid.UUID, horizon: str = "24h") -> dict[str, Any]:
    return {"publish_attempt_id": str(attempt_id), "horizon": horizon}


async def new_job(r: Rig, attempt_id: uuid.UUID, horizon: str = "24h", **kwargs: Any) -> uuid.UUID:
    return await add_job(
        r.engine, r.c.workspace_id, "metrics_pull", payload(attempt_id, horizon), **kwargs
    )


async def pull(
    r: Rig,
    attempt_id: uuid.UUID,
    horizon: str = "24h",
    *,
    job_id: uuid.UUID | None = None,
    workspace_id: uuid.UUID | None = None,
    publishers: Any = None,
) -> dict[str, Any]:
    """The handler called directly, as the worker would call it."""
    job_id = job_id or await new_job(r, attempt_id, horizon)
    if workspace_id is None:
        ctx = r.ctx(job_id)
    else:
        queue = mod("app.workers.queue")
        ctx = queue.JobContext(job_id, workspace_id, 1, queue.JobQueue(r.engine, "direct", 300))
    result: dict[str, Any] = await pull_handler(r, publishers)(ctx, payload(attempt_id, horizon))
    return result


async def seeded_attempt(r: Rig, **attempt: Any) -> tuple[SeededPost, uuid.UUID]:
    """A published post with an Instagram variant and its (by default live) attempt."""
    s = await r.seed(status="published")
    attempt_id = await add_attempt(
        r.engine, r.c.workspace_id, s.post_id, s.variants["instagram"], "instagram", **attempt
    )
    return s, attempt_id


def probe_on_all(r: Rig, probe: Probe) -> Probe:
    r.route(**{p: probe for p in PLATFORMS})
    return probe


async def finish_others(engine: Any, job_id: uuid.UUID) -> None:
    await sql(
        engine,
        "UPDATE jobs SET status = 'succeeded' WHERE id <> :i AND status IN ('queued', 'running')",
        i=job_id,
    )


async def untouched(r: Rig, post_id: uuid.UUID) -> tuple[Any, ...]:
    post = await one(
        r.engine,
        "SELECT status, failure_reason, publish_job_id, updated_at FROM posts WHERE id = :i",
        i=post_id,
    )
    return post, await attempts_of(r.engine, post_id)


class TestFR_I1:
    # AC 6: scheduling at publish time
    async def test_fr_i1_6_scheduling_a_live_post_gets_fifteen_jobs_per_variant(
        self, committed: Committed, rig: Rig
    ) -> None:
        s, _ = await claimed(rig, platforms=("instagram", "facebook"))
        await rig.run_once()
        assert (await post_row(rig.engine, s.post_id))["status"] == "published"
        attempts = await attempts_of(rig.engine, s.post_id)
        assert len(attempts) == 2
        jobs = await pull_jobs(rig.engine, committed.workspace_id)
        assert len(jobs) == 30
        by_key = {(j["payload"]["publish_attempt_id"], j["payload"]["horizon"]): j for j in jobs}
        assert len(by_key) == 30
        for a in attempts:
            assert a["finished_at"] is not None
            for h, span in zip(NAMES, SPANS, strict=True):
                job = by_key[(str(a["id"]), h)]
                assert job["workspace_id"] == committed.workspace_id
                assert job["payload"] == {"publish_attempt_id": str(a["id"]), "horizon": h}
                assert job["dedupe_key"] == f"metrics:{a['post_variant_id']}:{h}"
                assert job["max_attempts"] == 8
                assert job["status"] == "queued"
                assert job["run_after"] - a["finished_at"] == span

    async def test_fr_i1_6_scheduling_a_repeat_publish_run_adds_no_jobs(
        self, committed: Committed, rig: Rig
    ) -> None:
        s, job_id = await claimed(rig)
        await rig.run_once()
        assert len(await pull_jobs(rig.engine, committed.workspace_id)) == 15
        await rig.handler(rig.ctx(job_id), {"post_id": str(s.post_id)})
        assert len(await pull_jobs(rig.engine, committed.workspace_id)) == 15

    async def test_fr_i1_6_scheduling_an_export_gets_no_jobs(
        self, committed: Committed, rig: Rig
    ) -> None:
        rig.route(**{p: export_publisher(rig.storage) for p in PLATFORMS})
        s, _ = await claimed(rig)
        await rig.run_once()
        assert (await post_row(rig.engine, s.post_id))["status"] == "exported"
        assert await pull_jobs(rig.engine, committed.workspace_id) == []

    async def test_fr_i1_6_scheduling_only_the_live_variant_of_a_mixed_post_gets_jobs(
        self, committed: Committed, rig: Rig
    ) -> None:
        rig.route(facebook=export_publisher(rig.storage))
        s, _ = await claimed(rig, platforms=("instagram", "facebook"))
        await rig.run_once()
        assert (await post_row(rig.engine, s.post_id))["status"] == "exported"
        live_attempt = next(
            a for a in await attempts_of(rig.engine, s.post_id) if a["platform"] == "instagram"
        )
        jobs = await pull_jobs(rig.engine, committed.workspace_id)
        assert len(jobs) == 15
        assert {j["payload"]["publish_attempt_id"] for j in jobs} == {str(live_attempt["id"])}

    async def test_fr_i1_6_scheduling_a_failed_publish_gets_no_jobs(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage, fail_before=[publish_error("media_rejected", "No.", False)])
        s, _ = await claimed(r)
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "failed"
        assert await pull_jobs(r.engine, committed.workspace_id) == []

    async def test_fr_i1_6_scheduling_an_in_doubt_resend_gets_its_jobs_once(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage, fail_after=[RuntimeError()])
        s, job_id = await claimed(r)
        await r.run_once()  # accepted, then the answer is lost: in doubt
        assert await pull_jobs(r.engine, committed.workspace_id) == []
        await requeue_now(r.engine, job_id)
        await r.run_once()
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert attempt["status"] == "succeeded"
        jobs = await pull_jobs(r.engine, committed.workspace_id)
        assert len(jobs) == 15
        assert {j["payload"]["horizon"] for j in jobs} == set(NAMES)
        assert {j["payload"]["publish_attempt_id"] for j in jobs} == {str(attempt["id"])}

    # AC 7: the metrics_pull handler, one test per branch
    async def test_fr_i1_7_pull_stores_one_row(self, rig: Rig) -> None:
        probe = probe_on_all(rig, Probe())
        s, attempt_id = await seeded_attempt(rig)
        assert await pull(rig, attempt_id, "24h") == {"outcome": "stored"}
        [row] = await snapshots_of(rig.engine, s.variants["instagram"])
        assert {f: row[f] for f in FIELDS} == FIXED_ROW
        assert (row["horizon"], row["platform"], row["post_id"]) == (
            "24h",
            "instagram",
            s.post_id,
        )
        assert row["workspace_id"] == rig.c.workspace_id
        [(remote_id, kwargs)] = probe.calls
        assert remote_id.startswith("fake-post-")
        assert kwargs == {
            "brand_id": s.brand_id,
            "platform": "instagram",
            "aggregator_profile_key": None,
        }

    async def test_fr_i1_7_pull_a_late_run_is_stored_under_its_horizon(self, rig: Rig) -> None:
        probe_on_all(rig, Probe())
        s, attempt_id = await seeded_attempt(rig, finished_at=datetime.now(UTC) - timedelta(days=3))
        assert await pull(rig, attempt_id, "1h") == {"outcome": "stored"}
        [row] = await snapshots_of(rig.engine, s.variants["instagram"])
        assert row["horizon"] == "1h"
        attempt = (await attempts_of(rig.engine, s.post_id))[0]
        assert row["created_at"] - attempt["finished_at"] > timedelta(hours=1)
        assert row["created_at"] > datetime.now(UTC) - timedelta(minutes=5)

    async def test_fr_i1_7_pull_the_same_payload_again_is_skipped(self, rig: Rig) -> None:
        probe = probe_on_all(rig, Probe())
        s, attempt_id = await seeded_attempt(rig)
        assert await pull(rig, attempt_id) == {"outcome": "stored"}
        assert await pull(rig, attempt_id) == SKIPPED
        assert len(probe.calls) == 1  # the second run never asks the platform
        assert len(await snapshots_of(rig.engine, s.variants["instagram"])) == 1

    async def test_fr_i1_7_pull_another_horizon_of_the_variant_is_its_own_row(
        self, rig: Rig
    ) -> None:
        probe_on_all(rig, Probe())
        s, attempt_id = await seeded_attempt(rig)
        assert await pull(rig, attempt_id, "24h") == {"outcome": "stored"}
        assert await pull(rig, attempt_id, "72h") == {"outcome": "stored"}
        rows_ = await snapshots_of(rig.engine, s.variants["instagram"])
        assert sorted(r["horizon"] for r in rows_) == ["24h", "72h"]

    async def test_fr_i1_7_pull_a_concurrent_insert_wins_and_is_kept(self, rig: Rig) -> None:
        s, attempt_id = await seeded_attempt(rig)

        async def insert_meanwhile() -> None:
            await add_snapshot(
                rig.engine,
                rig.c.workspace_id,
                s.post_id,
                s.variants["instagram"],
                "instagram",
                "24h",
                impressions=7,
            )

        probe_on_all(rig, Probe(hook=insert_meanwhile))
        assert await pull(rig, attempt_id, "24h") == SKIPPED
        [row] = await snapshots_of(rig.engine, s.variants["instagram"])
        assert (row["impressions"], row["reach"]) == (7, None)

    async def test_fr_i1_7_pull_a_post_deleted_during_the_fetch_is_skipped(self, rig: Rig) -> None:
        s, attempt_id = await seeded_attempt(rig)

        async def delete_post() -> None:
            await sql(rig.engine, "DELETE FROM posts WHERE id = :i", i=s.post_id)

        probe_on_all(rig, Probe(hook=delete_post))
        assert await pull(rig, attempt_id) == SKIPPED  # no FK error is raised
        assert await snapshots_of(rig.engine, s.variants["instagram"]) == []
        assert (
            await rows(
                rig.engine, "SELECT id FROM metric_snapshots WHERE post_id = :p", p=s.post_id
            )
            == []
        )

    async def test_fr_i1_7_pull_a_cancel_during_the_fetch_raises_and_stores_nothing(
        self, rig: Rig
    ) -> None:
        s, attempt_id = await seeded_attempt(rig)
        job_id = await new_job(rig, attempt_id)

        async def cancel() -> None:
            await sql(rig.engine, "UPDATE jobs SET cancel_requested = true WHERE id = :i", i=job_id)

        probe_on_all(rig, Probe(hook=cancel))
        with pytest.raises(mod("app.workers.queue").JobCancelled):
            await pull(rig, attempt_id, job_id=job_id)
        assert await snapshots_of(rig.engine, s.variants["instagram"]) == []

    async def test_fr_i1_7_pull_a_cancel_before_the_fetch_calls_no_publisher(
        self, rig: Rig
    ) -> None:
        s, attempt_id = await seeded_attempt(rig)
        job_id = await new_job(rig, attempt_id)
        await sql(rig.engine, "UPDATE jobs SET cancel_requested = true WHERE id = :i", i=job_id)
        probe = probe_on_all(rig, Probe())
        with pytest.raises(mod("app.workers.queue").JobCancelled):
            await pull(rig, attempt_id, job_id=job_id)
        assert probe.calls == []
        assert await snapshots_of(rig.engine, s.variants["instagram"]) == []

    async def test_fr_i1_7_pull_no_metrics_writes_no_row(self, rig: Rig) -> None:
        probe = probe_on_all(rig, Probe(none=True))
        s, attempt_id = await seeded_attempt(rig)
        assert await pull(rig, attempt_id) == {"outcome": "no_metrics"}
        assert len(probe.calls) == 1
        assert await snapshots_of(rig.engine, s.variants["instagram"]) == []

    @pytest.mark.parametrize(
        "case", ["post_deleted", "export_key", "failed", "no_remote_id", "other_workspace"]
    )
    async def test_fr_i1_7_pull_skips_an_attempt_that_is_not_a_live_one(
        self, case: str, rig: Rig
    ) -> None:
        probe = probe_on_all(rig, Probe())
        variants: dict[str, dict[str, Any]] = {
            "export_key": {"export_key": "ws/x/export.zip"},
            "failed": {"status": "failed"},
            "no_remote_id": {"remote_id": None},
        }
        s, attempt_id = await seeded_attempt(rig, **variants.get(case, {}))
        workspace_id = None
        if case == "post_deleted":
            await sql(rig.engine, "DELETE FROM posts WHERE id = :i", i=s.post_id)
        if case == "other_workspace":
            workspace_id = uuid.uuid4()
        assert await pull(rig, attempt_id, workspace_id=workspace_id) == SKIPPED
        assert probe.calls == []
        assert await snapshots_of(rig.engine, s.variants["instagram"]) == []

    async def test_fr_i1_7_pull_a_missing_attempt_is_skipped(self, rig: Rig) -> None:
        probe = probe_on_all(rig, Probe())
        assert await pull(rig, uuid.uuid4()) == SKIPPED
        assert probe.calls == []

    @pytest.mark.parametrize("bad", ["2d", "91d", "24H", None], ids=["2d", "91d", "24H", "none"])
    async def test_fr_i1_7_pull_a_bad_horizon_is_refused(self, bad: str | None, rig: Rig) -> None:
        _, attempt_id = await seeded_attempt(rig)
        probe = probe_on_all(rig, Probe())
        job_id = await new_job(rig, attempt_id)
        body: dict[str, Any] = {"publish_attempt_id": str(attempt_id)}
        if bad is not None:
            body["horizon"] = bad
        with pytest.raises(Exception) as caught:  # noqa: B017, PT011
            await pull_handler(rig)(rig.ctx(job_id), body)
        assert caught.type.__name__ == "ValidationError"
        assert probe.calls == []

    # AC 8: failures go through the worker
    async def run_failing(
        self, r: Rig, error: Exception, *, attempts: int = 0
    ) -> tuple[SeededPost, uuid.UUID, uuid.UUID]:
        probe_on_all(r, Probe(error=error))
        s, attempt_id = await seeded_attempt(r)
        job_id = await new_job(r, attempt_id, max_attempts=8)
        await finish_others(r.engine, job_id)
        await requeue_now(r.engine, job_id)
        if attempts:
            await sql(r.engine, "UPDATE jobs SET attempts = :n WHERE id = :i", n=attempts, i=job_id)
        before = await untouched(r, s.post_id)
        worker = make_worker(r.engine, handlers={"metrics_pull": pull_handler(r)})
        assert await asyncio.wait_for(worker.run_once(), 5) is True
        assert await untouched(r, s.post_id) == before  # no side effects
        assert await snapshots_of(r.engine, s.variants["instagram"]) == []
        return s, attempt_id, job_id

    async def test_fr_i1_8_failure_a_retryable_error_requeues_with_backoff(self, rig: Rig) -> None:
        err = publish_error("rate_limited", "Our publishing partner is busy.", True)
        _, _, job_id = await self.run_failing(rig, err)
        job = await job_row(rig.engine, job_id)
        assert (job["status"], job["attempts"], job["max_attempts"]) == ("queued", 1, 8)
        assert job["error"]["code"] == "rate_limited"
        wait = await one(
            rig.engine, "SELECT run_after - now() AS d FROM jobs WHERE id = :i", i=job_id
        )
        assert wait is not None
        delay = timedelta(seconds=mod("app.workers.queue").backoff_seconds(1))
        assert abs(wait["d"] - delay) <= timedelta(seconds=1)

    async def test_fr_i1_8_failure_the_last_attempt_ends_dead(self, rig: Rig) -> None:
        err = publish_error("rate_limited", "Our publishing partner is busy.", True)
        _, _, job_id = await self.run_failing(rig, err, attempts=7)
        job = await job_row(rig.engine, job_id)
        assert (job["status"], job["attempts"]) == ("dead", 8)
        assert job["error"]["code"] == "rate_limited"

    async def test_fr_i1_8_failure_a_permanent_error_ends_succeeded_as_failed(
        self, rig: Rig
    ) -> None:
        err = publish_error("metrics_unavailable", "Instagram has no results for this post.", False)
        _, _, job_id = await self.run_failing(rig, err)
        job = await job_row(rig.engine, job_id)
        assert job["status"] == "succeeded"
        assert job["result"] == {"outcome": "failed", "code": "metrics_unavailable"}

    # AC 9: the aggregator route
    async def aggregator(
        self, r: Rig, *, via: bool = True, profile: bool = True
    ) -> tuple[SeededPost, uuid.UUID, Any, str, str]:
        settings = Settings(_env_file=None)
        pubs = mod("app.providers.publishers").build_publishers(settings, r.storage)
        s = await r.seed(status="published")
        key = f"fake-profile-{uuid.uuid4().hex}"
        if profile:
            aad = mod("app.domain.social_accounts").profile_key_aad(s.brand_id)
            blob = mod("app.core.security").secret_box(settings).encrypt(key, aad)
            await sql(
                r.engine,
                "INSERT INTO aggregator_profiles (id, workspace_id, brand_id, profile_key) "
                "VALUES (gen_random_uuid(), :w, :b, :k)",
                w=r.c.workspace_id,
                b=s.brand_id,
                k=blob,
            )
        remote_id = "fake-post-" + uuid.uuid4().hex[:16]
        attempt_id = await add_attempt(
            r.engine,
            r.c.workspace_id,
            s.post_id,
            s.variants["instagram"],
            "instagram",
            remote_id=remote_id,
            via_aggregator=via,
        )
        return s, attempt_id, pubs, key, remote_id

    @staticmethod
    def analytics_requests(pubs: Any) -> list[httpx.Request]:
        fake = pubs["instagram"].client.fake
        return [q for q in fake.requests if q.url.path == "/api/analytics/post"]

    async def test_fr_i1_9_aggregator_route_sends_the_decrypted_key_and_stores_the_default(
        self, rig: Rig
    ) -> None:
        s, attempt_id, pubs, key, remote_id = await self.aggregator(rig)
        assert await pull(rig, attempt_id, publishers=pubs) == {"outcome": "stored"}
        [sent] = self.analytics_requests(pubs)
        assert sent.method == "POST"
        assert sent.headers["profile-key"] == key
        assert json.loads(sent.content) == {"id": remote_id, "platforms": ["instagram"]}
        [row] = await snapshots_of(rig.engine, s.variants["instagram"])
        assert {f: row[f] for f in FIELDS} == FIXED_ROW

    async def test_fr_i1_9_aggregator_route_a_non_aggregator_attempt_sends_nothing(
        self, rig: Rig
    ) -> None:
        s, attempt_id, pubs, _, _ = await self.aggregator(rig, via=False)
        assert await pull(rig, attempt_id, publishers=pubs) == {"outcome": "no_metrics"}
        assert pubs["instagram"].client.fake.requests == []
        assert await snapshots_of(rig.engine, s.variants["instagram"]) == []

    async def test_fr_i1_9_aggregator_route_a_missing_profile_is_account_disconnected(
        self, rig: Rig
    ) -> None:
        s, attempt_id, pubs, _, _ = await self.aggregator(rig, profile=False)
        with capture_logs() as logs:
            got = await pull(rig, attempt_id, publishers=pubs)
        assert got == {"outcome": "failed", "code": "account_disconnected"}
        assert pubs["instagram"].client.fake.requests == []
        assert await snapshots_of(rig.engine, s.variants["instagram"]) == []
        [event] = [e for e in logs if e["event"] == "metrics_pull_failed"]
        assert event["code"] == "account_disconnected"

    # AC 10: no secrets in logs
    async def run_worker(self, r: Rig, pubs: Any, attempt_id: uuid.UUID) -> uuid.UUID:
        job_id = await new_job(r, attempt_id, max_attempts=8)
        await finish_others(r.engine, job_id)
        await requeue_now(r.engine, job_id)
        worker = make_worker(r.engine, handlers={"metrics_pull": pull_handler(r, pubs)})
        assert await asyncio.wait_for(worker.run_once(), 5) is True
        return job_id

    @pytest.mark.parametrize("branch", ["stored", "retryable", "permanent"])
    async def test_fr_i1_10_secrets_stay_out_of_logs_and_job_errors(
        self, branch: str, rig: Rig
    ) -> None:
        s, attempt_id, pubs, key, remote_id = await self.aggregator(rig)
        text = "LEAKY-RESPONSE-TEXT"
        fake = pubs["instagram"].client.fake
        if branch == "retryable":
            body = {
                "status": "error",
                "errors": [{"platform": "instagram", "code": 125, "message": text}],
            }
            fake.fail_next.append(httpx.Response(429, json=body))
        if branch == "permanent":
            body = {
                "status": "error",
                "errors": [{"platform": "instagram", "code": 404, "message": text}],
            }
            fake.fail_next.append(httpx.Response(404, json=body))
        with capture_logs() as logs:
            job_id = await self.run_worker(rig, pubs, attempt_id)
        job = await job_row(rig.engine, job_id)
        assert {
            "stored": ("succeeded", {"outcome": "stored"}),
            "retryable": ("queued", None),
            "permanent": ("succeeded", {"outcome": "failed", "code": "metrics_unavailable"}),
        }[branch] == (job["status"], job["result"])
        assert leaks(logs, key, remote_id, text) == []
        assert leaks([{"error": job["error"], "result": job["result"]}], key, remote_id, text) == []
        failed = [e for e in logs if e["event"] == "metrics_pull_failed"]
        if branch == "permanent":
            [event] = failed
            assert set(event) == {
                "event",
                "log_level",
                "post_variant_id",
                "platform",
                "horizon",
                "code",
            }
            assert str(event["post_variant_id"]) == str(s.variants["instagram"])
            assert (event["platform"], event["horizon"], event["code"]) == (
                "instagram",
                "24h",
                "metrics_unavailable",
            )
        else:
            assert failed == []

    # AC 15: the table
    async def seeded_variant(self, committed: Committed) -> tuple[SeededPost, dict[str, Any]]:
        s = await seed_one(committed)
        values: dict[str, Any] = {
            "w": committed.workspace_id,
            "p": s.post_id,
            "v": s.variants["instagram"],
        }
        return s, values

    @staticmethod
    async def insert(committed: Committed, values: dict[str, Any], horizon: str) -> None:
        await sql(
            committed.engine,
            "INSERT INTO metric_snapshots (id, workspace_id, post_id, post_variant_id, platform, "
            "horizon) VALUES (gen_random_uuid(), :w, :p, :v, 'instagram', :h)",
            h=horizon,
            **values,
        )

    async def test_fr_i1_15_migration_a_duplicate_variant_and_horizon_is_refused(
        self, committed: Committed
    ) -> None:
        _, values = await self.seeded_variant(committed)
        await self.insert(committed, values, "24h")
        await self.insert(committed, values, "72h")  # another horizon is fine
        with pytest.raises(IntegrityError) as caught:
            await self.insert(committed, values, "24h")
        assert "uq_metric_snapshots_post_variant_id" in str(caught.value.orig)

    @pytest.mark.parametrize("horizon", ["2d", "91d", "1H", "", "90d"])
    async def test_fr_i1_15_migration_an_unknown_horizon_is_refused(
        self, horizon: str, committed: Committed
    ) -> None:
        _, values = await self.seeded_variant(committed)
        with pytest.raises(IntegrityError) as caught:
            await self.insert(committed, values, horizon)
        assert "ck_metric_snapshots_horizon_valid" in str(caught.value.orig)

    async def test_fr_i1_15_migration_all_fifteen_horizons_are_accepted(
        self, committed: Committed
    ) -> None:
        s, values = await self.seeded_variant(committed)
        for h in NAMES:
            await self.insert(committed, values, h)
        rows_ = await snapshots_of(committed.engine, s.variants["instagram"])
        assert sorted(r["horizon"] for r in rows_) == sorted(NAMES)
        assert all(r[f] is None for r in rows_ for f in FIELDS)  # null means no value

    async def test_fr_i1_15_migration_deleting_the_post_deletes_its_snapshots(
        self, committed: Committed
    ) -> None:
        s, values = await self.seeded_variant(committed)
        await self.insert(committed, values, "24h")
        await sql(committed.engine, "DELETE FROM posts WHERE id = :i", i=s.post_id)
        assert await snapshots_of(committed.engine, s.variants["instagram"]) == []


async def seed_one(committed: Committed) -> SeededPost:
    return await seed_post(committed.engine, committed.workspace_id, status="published")


@pytest.fixture
async def web(
    committed: Committed, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[httpx.AsyncClient]:
    """The app over the committed database, with calendar.now pinned (lesson 35)."""
    monkeypatch.setattr(calendar(), "now", lambda: NOW)
    app = make_app()

    async def db() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(committed.engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[mod("app.db.session").get_db] = db
    async with client_for(app) as client:
        client.base_url = httpx.URL("https://test")
        yield client


@pytest.fixture
async def other_workspace(committed: Committed) -> AsyncIterator[uuid.UUID]:
    ws = accounts().Workspace(name="Other Kitchen")
    async with AsyncSession(committed.engine, expire_on_commit=False) as s:
        s.add(ws)
        await s.commit()
    yield uuid.UUID(str(ws.id))
    await sql(committed.engine, "DELETE FROM workspaces WHERE id = :i", i=ws.id)


def error_code(r: httpx.Response) -> str:
    code: str = r.json()["error"]["code"]
    return code


class TestFR_I3:
    # AC 11: per-post metrics
    async def get(
        self, web: httpx.AsyncClient, committed: Committed, post_id: uuid.UUID, role: str = "viewer"
    ) -> httpx.Response:
        token = await committed.sign_in(role)
        return await web.get(f"/v1/posts/{post_id}/metrics", headers=as_(token))

    async def seed_four(self, committed: Committed) -> tuple[Posted, dict[str, datetime]]:
        e, ws = committed.engine, committed.workspace_id
        brand = await add_brand(e, ws)
        p = await add_post(e, ws, brand, ("instagram", "facebook", "gbp", "linkedin"))
        published = {"instagram": NOW - timedelta(days=15), "linkedin": NOW - timedelta(minutes=10)}
        await live(e, ws, p, "instagram", published["instagram"], via_aggregator=True)
        await live(
            e, ws, p, "facebook", NOW - timedelta(days=2), remote_id=None, export_key="ws/x/e.zip"
        )
        await live(e, ws, p, "linkedin", published["linkedin"])
        iv, base = p.variants["instagram"], published["instagram"]
        for h, values in (
            (
                "14d",
                {"reach": 200, "likes": 10, "comments": 5},
            ),  # written first: order is by horizon
            ("1h", {"reach": 50, "likes": 1}),
            ("24h", {"reach": 100, "likes": 2}),
            ("7d", {"reach": 150, "likes": 5}),
        ):
            at = base + mod("app.services.analytics").HORIZONS[h]
            await add_snapshot(e, ws, p.post_id, iv, "instagram", h, at=at, **values)
        return p, published

    async def test_fr_i3_11_post_metrics_one_entry_per_variant_in_platform_order(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        p, published = await self.seed_four(committed)
        r = await self.get(web, committed, p.post_id)
        assert r.status_code == 200, r.text
        body = r.json()
        assert set(body) == {"post_id", "variants"}
        assert body["post_id"] == str(p.post_id)
        assert [v["platform"] for v in body["variants"]] == [
            "instagram",
            "facebook",
            "gbp",
            "linkedin",
        ]
        ig, fb, gbp, li = body["variants"]
        for v in body["variants"]:
            assert set(v) == {
                "post_variant_id",
                "platform",
                "measured",
                "published_at",
                "next_pull_at",
                "latest",
                "snapshots",
            }
            assert v["post_variant_id"] == str(p.variants[v["platform"]])
        # instagram: measured, four snapshots, the 14d one is the latest
        assert ig["measured"] is True
        assert stamp(ig["published_at"]) == published["instagram"]
        assert [s["horizon"] for s in ig["snapshots"]] == ["1h", "24h", "7d", "14d"]
        assert all(set(s) == SNAPSHOT_KEYS for s in ig["snapshots"])
        assert ig["latest"] == ig["snapshots"][-1]
        assert ig["latest"]["horizon"] == "14d"
        assert (ig["latest"]["reach"], ig["latest"]["likes"], ig["latest"]["comments"]) == (
            200,
            10,
            5,
        )
        assert (ig["latest"]["shares"], ig["latest"]["saves"]) == (None, None)
        assert ig["latest"]["engagements"] == 15
        assert ig["latest"]["engagement_rate"] == 0.075
        assert stamp(ig["latest"]["fetched_at"]) == published["instagram"] + timedelta(days=14)
        assert stamp(ig["next_pull_at"]) == published["instagram"] + timedelta(days=21)
        # linkedin: published ten minutes ago, nothing pulled yet
        assert li["measured"] is True
        assert stamp(li["published_at"]) == published["linkedin"]
        assert (li["latest"], li["snapshots"]) == (None, [])
        assert stamp(li["next_pull_at"]) == published["linkedin"] + timedelta(hours=1)
        # an export and an unpublished variant have no data
        for v in (fb, gbp):
            assert v["measured"] is False
            assert (v["published_at"], v["next_pull_at"], v["latest"], v["snapshots"]) == (
                None,
                None,
                None,
                [],
            )

    async def test_fr_i3_11_post_metrics_a_failed_variant_is_not_measured(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        p = await add_post(e, ws, await add_brand(e, ws), status="failed")
        await live(e, ws, p, "instagram", NOW - timedelta(hours=1), status="failed")
        r = await self.get(web, committed, p.post_id)
        assert r.status_code == 200, r.text
        [v] = r.json()["variants"]
        assert v["measured"] is False
        assert (v["published_at"], v["next_pull_at"], v["latest"], v["snapshots"]) == (
            None,
            None,
            None,
            [],
        )

    async def test_fr_i3_11_post_metrics_past_every_horizon_has_no_next_pull(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        p = await add_post(e, ws, await add_brand(e, ws))
        await live(e, ws, p, "instagram", NOW - timedelta(days=85))
        r = await self.get(web, committed, p.post_id)
        assert r.status_code == 200, r.text
        [v] = r.json()["variants"]
        assert v["measured"] is True
        assert v["next_pull_at"] is None

    async def test_fr_i3_11_post_metrics_a_horizon_exactly_now_is_not_in_the_future(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        p = await add_post(e, ws, await add_brand(e, ws))
        await live(e, ws, p, "instagram", NOW - timedelta(days=14))  # 14d is now, 21d is next
        r = await self.get(web, committed, p.post_id)
        [v] = r.json()["variants"]
        assert stamp(v["next_pull_at"]) == NOW + timedelta(days=7)

    async def test_fr_i3_11_post_metrics_zero_reach_has_a_null_rate(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        p = await add_post(e, ws, await add_brand(e, ws))
        await live(e, ws, p, "instagram", NOW - timedelta(hours=2))
        await add_snapshot(
            e, ws, p.post_id, p.variants["instagram"], "instagram", "1h", reach=0, likes=4
        )
        r = await self.get(web, committed, p.post_id)
        [v] = r.json()["variants"]
        assert (v["latest"]["reach"], v["latest"]["engagements"]) == (0, 4)
        assert v["latest"]["engagement_rate"] is None

    async def test_fr_i3_11_post_metrics_all_four_engagement_fields_null_gives_null(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        p = await add_post(e, ws, await add_brand(e, ws))
        await live(e, ws, p, "instagram", NOW - timedelta(hours=2))
        await add_snapshot(
            e, ws, p.post_id, p.variants["instagram"], "instagram", "1h", reach=100, clicks=3
        )
        r = await self.get(web, committed, p.post_id)
        [v] = r.json()["variants"]
        assert v["latest"]["engagements"] is None
        assert v["latest"]["engagement_rate"] is None
        assert (v["latest"]["reach"], v["latest"]["clicks"]) == (100, 3)

    async def test_fr_i3_11_post_metrics_another_workspace_gets_404(
        self, web: httpx.AsyncClient, committed: Committed, other_workspace: uuid.UUID
    ) -> None:
        e = committed.engine
        p = await add_post(e, other_workspace, await add_brand(e, other_workspace))
        r = await self.get(web, committed, p.post_id)
        assert r.status_code == 404
        assert error_code(r) == "post_not_found"
        r = await self.get(web, committed, uuid.uuid4())
        assert (r.status_code, error_code(r)) == (404, "post_not_found")

    async def test_fr_i3_11_post_metrics_needs_a_session(self, web: httpx.AsyncClient) -> None:
        r = await web.get(f"/v1/posts/{uuid.uuid4()}/metrics")
        assert r.status_code == 401

    # AC 14: the schema
    NULLABLE = {
        "SnapshotOut": {
            "impressions",
            "reach",
            "likes",
            "comments",
            "shares",
            "saves",
            "clicks",
            "engagements",
            "engagement_rate",
        },
        "VariantMetricsOut": {"published_at", "next_pull_at", "latest"},
        "OverviewOut": {"impressions", "reach", "engagements", "engagement_rate"},
        "PostMetricsOut": set(),
    }

    @staticmethod
    def is_nullable(prop: dict[str, Any]) -> bool:
        return any(b.get("type") == "null" for b in prop.get("anyOf", [])) or (
            prop.get("type") == "null"
        )

    def schemas(self) -> dict[str, Any]:
        found: dict[str, Any] = make_app().openapi()["components"]["schemas"]
        return found

    def test_fr_i3_14_schema_the_four_models_exist_and_each_field_has_a_description(
        self,
    ) -> None:
        schemas = self.schemas()
        for name in self.NULLABLE:
            assert name in schemas, name
            for field, prop in schemas[name]["properties"].items():
                assert prop.get("description"), f"{name}.{field} has no description"

    def test_fr_i3_14_schema_nullable_properties_say_null_and_the_rest_are_not_null(
        self,
    ) -> None:
        schemas = self.schemas()
        for name, nullable in self.NULLABLE.items():
            props = schemas[name]["properties"]
            for field, prop in props.items():
                if field in nullable:
                    assert self.is_nullable(prop), f"{name}.{field} is not nullable"
                    assert "null" in prop["description"], f"{name}.{field} says nothing on null"
                else:
                    assert not self.is_nullable(prop), f"{name}.{field} must not be nullable"
            assert nullable <= set(props)

    def test_fr_i3_14_schema_the_overview_property_is_named_from(self) -> None:
        props = self.schemas()["OverviewOut"]["properties"]
        assert "from" in props
        assert "from_" not in props
        assert {"brand_id", "timezone", "to", "posts_published", "link_clicks"} <= set(props)

    def test_fr_i3_14_schema_horizon_is_an_enum_of_the_fifteen_and_platform_of_four(self) -> None:
        schemas = self.schemas()
        assert schemas["SnapshotOut"]["properties"]["horizon"]["enum"] == NAMES
        platform = schemas["VariantMetricsOut"]["properties"]["platform"]
        assert platform["enum"] == ["instagram", "facebook", "gbp", "linkedin"]

    def test_fr_i3_14_schema_the_overview_rate_says_it_is_not_engagements_over_reach(
        self,
    ) -> None:
        props = self.schemas()["OverviewOut"]["properties"]
        assert "not" in props["engagement_rate"]["description"].lower()
        assert "engagements / reach" in props["engagement_rate"]["description"]
        assert "include" in props["reach"]["description"].lower()
        assert "include" in props["engagements"]["description"].lower()

    def test_fr_i3_14_schema_both_routes_are_documented_and_not_public(self) -> None:
        paths = make_app().openapi()["paths"]
        assert "get" in paths["/v1/posts/{post_id}/metrics"]
        assert "get" in paths["/v1/brands/{brand_id}/analytics/overview"]


class TestFR_I2:
    # AC 12: overview numbers
    async def get(
        self,
        web: httpx.AsyncClient,
        committed: Committed,
        brand_id: uuid.UUID,
        query: str = "",
        role: str = "viewer",
    ) -> httpx.Response:
        token = await committed.sign_in(role)
        url = f"/v1/brands/{brand_id}/analytics/overview{query}"
        return await web.get(url, headers=as_(token))

    @staticmethod
    def window(start: date, end: date) -> tuple[datetime, datetime]:
        cal = calendar()
        tz = cal.zone(TZ)
        return cal.to_utc(start, "00:00", tz), cal.to_utc(end, "00:00", tz)

    def expected(self, brand: uuid.UUID, **numbers: Any) -> dict[str, Any]:
        return {
            "brand_id": str(brand),
            "timezone": TZ,
            "from": "2026-02-03",
            "to": "2026-03-03",
            "posts_published": 0,
            "impressions": None,
            "reach": None,
            "engagements": None,
            "engagement_rate": None,
            "link_clicks": 0,
            "cost_usd": 0,
        } | numbers

    async def test_fr_i2_12_overview_numbers_follow_the_latest_snapshots(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        start, _ = self.window(date(2026, 2, 3), date(2026, 3, 3))
        brand = await add_brand(e, ws)
        two = await add_post(e, ws, brand, ("instagram", "facebook"))
        one_ = await add_post(e, ws, brand, ("gbp",))
        await live(e, ws, two, "instagram", NOW - timedelta(days=2))  # A
        await live(e, ws, two, "facebook", NOW - timedelta(days=3))  # B
        await live(e, ws, one_, "gbp", NOW - timedelta(days=1))  # C
        a, b, c = two.variants["instagram"], two.variants["facebook"], one_.variants["gbp"]
        await add_snapshot(
            e, ws, two.post_id, a, "instagram", "24h", impressions=100, reach=50, likes=1
        )
        await add_snapshot(
            e,
            ws,
            two.post_id,
            a,
            "instagram",
            "72h",
            impressions=1000,
            reach=200,
            likes=10,
            comments=5,
        )
        await add_snapshot(
            e, ws, two.post_id, b, "facebook", "7d", impressions=300, reach=90, likes=2
        )
        await add_snapshot(e, ws, two.post_id, b, "facebook", "14d", impressions=500, likes=4)
        await add_snapshot(e, ws, one_.post_id, c, "gbp", "1h", impressions=10, reach=0, likes=3)
        # not counted: an export, a variant published before `from` whose snapshots are fresh
        ex = await add_post(e, ws, brand, ("instagram",), status="exported")
        await live(e, ws, ex, "instagram", NOW - timedelta(days=2), remote_id=None, export_key="k")
        await add_snapshot(
            e, ws, ex.post_id, ex.variants["instagram"], "instagram", "1h", reach=999, likes=99
        )
        old = await add_post(e, ws, brand, ("instagram",))
        await live(e, ws, old, "instagram", start - timedelta(days=1))
        await add_snapshot(
            e, ws, old.post_id, old.variants["instagram"], "instagram", "24h",
            at=NOW - timedelta(days=1), impressions=9000, reach=5000, likes=100,
        )  # fmt: skip
        await add_clicks(e, ws, two, "instagram", NOW - timedelta(hours=1), 2)
        # the cost of writing the two counted posts, whenever that was
        for post, usd in ((two, "0.1"), (one_, "0.02"), (old, "9"), (ex, "7"), (None, "3")):
            await sql(
                e,
                "INSERT INTO usage_records (id, workspace_id, slot_id, provider, model,"
                " input_tokens, output_tokens, cost_usd, duration_ms, created_at) SELECT :i, :w,"
                " (SELECT slot_id FROM posts WHERE id = :p), 'fake', 'fake', 1, 1, :c, 1, now()",
                i=uuid.uuid4(),
                w=ws,
                p=post.post_id if post else None,
                c=Decimal(usd),
            )
        r = await self.get(web, committed, brand)
        assert r.status_code == 200, r.text
        assert r.json() == self.expected(
            brand,
            posts_published=2,
            impressions=1510,
            reach=200,
            engagements=22,
            engagement_rate=0.075,
            link_clicks=2,
            cost_usd=0.12,
        )

    async def test_fr_i2_12_overview_a_brand_without_live_variants_is_null_with_its_clicks(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        brand = await add_brand(e, ws)
        ex = await add_post(e, ws, brand, ("instagram",), status="exported")
        await live(e, ws, ex, "instagram", NOW - timedelta(days=1), remote_id=None, export_key="k")
        await add_clicks(e, ws, ex, "instagram", NOW - timedelta(hours=2), 3)
        r = await self.get(web, committed, brand)
        assert r.status_code == 200, r.text
        assert r.json() == self.expected(brand, link_clicks=3)

    async def test_fr_i2_12_overview_live_variants_without_snapshots_are_counted_with_null_numbers(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        brand = await add_brand(e, ws)
        for _ in range(2):
            p = await add_post(e, ws, brand)
            await live(e, ws, p, "instagram", NOW - timedelta(hours=3))
        r = await self.get(web, committed, brand)
        assert r.status_code == 200, r.text
        assert r.json() == self.expected(brand, posts_published=2)

    async def test_fr_i2_12_overview_zero_reach_gives_a_null_rate_without_an_error(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        brand = await add_brand(e, ws)
        p = await add_post(e, ws, brand)
        await live(e, ws, p, "instagram", NOW - timedelta(hours=3))
        await add_snapshot(
            e,
            ws,
            p.post_id,
            p.variants["instagram"],
            "instagram",
            "1h",
            impressions=5,
            reach=0,
            likes=5,
        )
        r = await self.get(web, committed, brand)
        assert r.status_code == 200, r.text
        assert r.json() == self.expected(
            brand, posts_published=1, impressions=5, reach=0, engagements=5
        )

    async def test_fr_i2_12_overview_a_post_with_two_live_variants_counts_once(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        brand = await add_brand(e, ws)
        p = await add_post(e, ws, brand, ("instagram", "facebook"))
        for platform in ("instagram", "facebook"):
            await live(e, ws, p, platform, NOW - timedelta(hours=3))
        r = await self.get(web, committed, brand)
        assert r.json()["posts_published"] == 1

    async def test_fr_i2_12_overview_window_edges_use_the_publish_time(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        start, end = self.window(date(2026, 2, 20), date(2026, 3, 1))
        brand = await add_brand(e, ws)
        tick = timedelta(microseconds=1)
        # (publish time, reach): the first and third are inside [start, end)
        cases = [(start, 10), (start - tick, 1000), (end - tick, 20), (end, 2000)]
        for finished, reach in cases:
            p = await add_post(e, ws, brand)
            await live(e, ws, p, "instagram", finished)
            # the snapshots are fetched after `to`, which plays no part
            await add_snapshot(
                e, ws, p.post_id, p.variants["instagram"], "instagram", "1h",
                at=end + timedelta(days=1), reach=reach, likes=1,
            )  # fmt: skip
        r = await self.get(web, committed, brand, "?from=2026-02-20&to=2026-03-01")
        assert r.status_code == 200, r.text
        body = r.json()
        assert (body["from"], body["to"]) == ("2026-02-20", "2026-03-01")
        assert (body["posts_published"], body["reach"], body["engagements"]) == (2, 30, 2)
        assert body["engagement_rate"] == round(2 / 30, 4)

    # AC 13: overview window
    @pytest.mark.parametrize(
        "query",
        [
            "?from=2026-02-20&to=2026-02-20",
            "?from=2026-02-21&to=2026-02-20",
            "?from=2025-11-01&to=2026-03-01",
            "?from=9999-12-31",
            "?from=1999-12-31&to=2000-01-05",
        ],
        ids=["equal", "reversed", "over_92_days", "year_9999", "before_2000"],
    )
    async def test_fr_i2_13_overview_range_is_refused(
        self, query: str, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        brand = await add_brand(committed.engine, committed.workspace_id)
        r = await self.get(web, committed, brand, query)
        assert r.status_code == 422, r.text
        assert error_code(r) == "invalid_range"

    async def test_fr_i2_13_overview_range_92_days_is_allowed(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        brand = await add_brand(committed.engine, committed.workspace_id)
        r = await self.get(web, committed, brand, "?from=2025-12-01&to=2026-03-03")
        assert r.status_code == 200, r.text
        assert (r.json()["from"], r.json()["to"]) == ("2025-12-01", "2026-03-03")

    async def test_fr_i2_13_overview_range_another_workspaces_brand_gets_404(
        self, web: httpx.AsyncClient, committed: Committed, other_workspace: uuid.UUID
    ) -> None:
        brand = await add_brand(committed.engine, other_workspace)
        r = await self.get(web, committed, brand)
        assert r.status_code == 404
        assert error_code(r) == "brand_not_found"
        r = await self.get(web, committed, uuid.uuid4())
        assert (r.status_code, error_code(r)) == (404, "brand_not_found")

    @pytest.mark.parametrize("role", ["viewer", "editor", "owner"])
    async def test_fr_i2_13_overview_range_any_member_may_read(
        self, role: str, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        brand = await add_brand(committed.engine, committed.workspace_id)
        r = await self.get(web, committed, brand, role=role)
        assert r.status_code == 200, r.text
        assert r.json() == self.expected(brand)

    async def test_fr_i2_13_overview_range_needs_a_session(self, web: httpx.AsyncClient) -> None:
        r = await web.get(f"/v1/brands/{uuid.uuid4()}/analytics/overview")
        assert r.status_code == 401


class TestFR_H6:
    # AC 21: an unpublished attempt is no longer measured
    async def unpublish_row(self, engine: Any, attempt_id: uuid.UUID) -> None:
        await sql(
            engine,
            "UPDATE publish_attempts SET unpublished_at = now() WHERE id = :i",
            i=attempt_id,
        )

    async def test_fr_h6_21_pull_skips_an_unpublished_attempt_without_a_partner_call(
        self, rig: Rig
    ) -> None:
        probe = probe_on_all(rig, Probe())
        s, attempt_id = await seeded_attempt(rig)
        await self.unpublish_row(rig.engine, attempt_id)
        assert await pull(rig, attempt_id) == SKIPPED
        assert probe.calls == []
        assert await snapshots_of(rig.engine, s.variants["instagram"]) == []

    async def test_fr_h6_21_an_unpublish_during_the_fetch_stores_nothing(self, rig: Rig) -> None:
        s, attempt_id = await seeded_attempt(rig)

        async def unpublish_meanwhile() -> None:
            await self.unpublish_row(rig.engine, attempt_id)

        probe = probe_on_all(rig, Probe(hook=unpublish_meanwhile))
        assert await pull(rig, attempt_id) == SKIPPED
        assert len(probe.calls) == 1  # it was live when the fetch began
        assert await snapshots_of(rig.engine, s.variants["instagram"]) == []
        assert (
            await rows(
                rig.engine, "SELECT id FROM metric_snapshots WHERE post_id = :p", p=s.post_id
            )
            == []
        )

    async def test_fr_h6_21_the_metrics_route_keeps_the_numbers_and_stops_the_schedule(
        self, web: httpx.AsyncClient, committed: Committed
    ) -> None:
        e, ws = committed.engine, committed.workspace_id
        p = await add_post(e, ws, await add_brand(e, ws), ("instagram", "facebook"))
        published = NOW - timedelta(hours=3)
        removed = await live(e, ws, p, "facebook", published, via_aggregator=True)
        await live(e, ws, p, "instagram", published, via_aggregator=True)
        await add_snapshot(
            e,
            ws,
            p.post_id,
            p.variants["facebook"],
            "facebook",
            "1h",
            at=published + timedelta(hours=1),
            reach=50,
            likes=2,
        )
        await self.unpublish_row(e, removed)
        token = await committed.sign_in("viewer")
        r = await web.get(f"/v1/posts/{p.post_id}/metrics", headers=as_(token))
        assert r.status_code == 200, r.text
        by = {v["platform"]: v for v in r.json()["variants"]}
        fb, ig = by["facebook"], by["instagram"]
        assert fb["measured"] is True
        assert stamp(fb["published_at"]) == published
        assert fb["next_pull_at"] is None
        assert [s["horizon"] for s in fb["snapshots"]] == ["1h"]
        assert fb["latest"]["reach"] == 50
        assert stamp(ig["next_pull_at"]) == published + timedelta(hours=24)
