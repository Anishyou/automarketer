import asyncio
import hashlib
import importlib
import io
import json
import re
import uuid
import zipfile
from collections.abc import AsyncIterator, Callable, Coroutine, Iterator, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from functools import cached_property, partial
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from structlog.testing import capture_logs

from app.core.settings import Settings
from app.providers.publishers.base import PostSpec, PublishResult
from app.providers.publishers.fake import FakePublisher
from tests.api.test_storage_route import request_target
from tests.conftest import Committed
from tests.helpers import (
    SeededPost,
    add_job,
    as_,
    client_for,
    job_row,
    link_brand,
    make_app,
    make_worker,
    park_notices,
    queue_cls,
    seed_post,
    sql,
    wait_for_status,
)
from tests.integration.test_brand_profile import profile
from tests.integration.test_brand_profile import seed as seed_profile
from tests.integration.test_crawl_job import other_workspace

PLATFORMS = ("instagram", "facebook", "gbp", "linkedin")
PAST = timedelta(days=-1)
IN_DOUBT_IG = (
    "Publishing stopped before it finished. Check Instagram before you publish this post again."
)


def mod(name: str) -> Any:
    return importlib.import_module(name)


def fake_publisher(**kwargs: Any) -> Any:
    return mod("app.providers.publishers.fake").FakePublisher(**kwargs)


def export_publisher(storage: Any) -> Any:
    return mod("app.providers.publishers.export").ExportPublisher(storage)


def publish_error(code: str, message: str, retryable: bool) -> Exception:
    err: Exception = mod("app.providers.publishers.base").PublishError(code, message, retryable)
    return err


def remote_id_of(key: str) -> str:
    return "fake-" + hashlib.sha256(key.encode()).hexdigest()[:16]


async def one(engine: AsyncEngine, statement: str, **params: Any) -> dict[str, Any] | None:
    async with engine.connect() as conn:
        row = (await conn.execute(text(statement), params)).first()
        return dict(row._mapping) if row is not None else None


async def post_row(engine: AsyncEngine, post_id: uuid.UUID) -> dict[str, Any]:
    row = await one(engine, "SELECT * FROM posts WHERE id = :i", i=post_id)
    assert row is not None
    return row


async def attempts_of(engine: AsyncEngine, post_id: uuid.UUID) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT * FROM publish_attempts WHERE post_id = :i ORDER BY created_at, id"),
            {"i": post_id},
        )
        return [dict(r._mapping) for r in result]


async def publish_jobs(engine: AsyncEngine, workspace_id: uuid.UUID) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT * FROM jobs WHERE workspace_id = :w AND type = 'publish' ORDER BY id"),
            {"w": workspace_id},
        )
        return [dict(r._mapping) for r in result]


async def make_due(engine: AsyncEngine, post_id: uuid.UUID) -> None:
    await sql(
        engine, "UPDATE posts SET publish_at = now() - interval '1 second' WHERE id = :i", i=post_id
    )


async def requeue_now(engine: AsyncEngine, job_id: uuid.UUID) -> None:
    await sql(
        engine, "UPDATE jobs SET run_after = now() - interval '1 second' WHERE id = :i", i=job_id
    )


def counts(
    scheduled: int = 0,
    reconciled: int = 0,
    claimed: int = 0,
    digests: int = 0,
    post_jobs: int = 0,
    recovered: int = 0,
    top_ups: int = 0,
    auto_approved: int = 0,
    learnings: int = 0,
) -> dict[str, int]:
    return {
        "scheduled": scheduled,
        "reconciled": reconciled,
        "claimed": claimed,
        "digests": digests,
        "post_jobs": post_jobs,
        "recovered": recovered,
        "top_ups": top_ups,
        "auto_approved": auto_approved,
        "learnings": learnings,
    }


def leaks(logs: Sequence[Mapping[str, Any]], *secrets: str | None) -> list[str]:
    return [s for s in secrets if s and any(s in repr(entry) for entry in logs)]


class Rig:
    """One committed workspace, local storage and one FakePublisher on every platform unless
    `routes` changes some of them; the publish handler and the tick both use those routes."""

    def __init__(self, c: Committed, storage: Any, **fake_kwargs: Any) -> None:
        self.c, self.engine, self.storage = c, c.engine, storage
        self._fake_kwargs, self._routes = fake_kwargs, dict[str, Any]()

    @cached_property
    def fake(self) -> Any:
        return fake_publisher(**self._fake_kwargs)

    @property
    def routes(self) -> dict[str, Any]:
        return {p: self.fake for p in PLATFORMS} | self._routes

    def route(self, **publishers: Any) -> "Rig":
        self._routes.update(publishers)
        return self

    @property
    def handler(self) -> Callable[..., Coroutine[Any, Any, Any]]:
        run = mod("app.workers.handlers.publish").run
        return partial(run, publishers=self.routes, storage=self.storage)

    def worker(self, **kwargs: Any) -> Any:
        return make_worker(self.engine, handlers={"publish": self.handler}, **kwargs)

    async def tick(self) -> dict[str, int]:
        result: dict[str, int] = await asyncio.wait_for(
            mod("app.workers.scheduler").tick(self.engine, publishers=self.routes), 5
        )
        return result

    async def seed(self, **kwargs: Any) -> SeededPost:
        kwargs.setdefault("storage", self.storage)
        return await seed_post(self.engine, self.c.workspace_id, **kwargs)

    async def run_once(self) -> None:
        await park_notices(self.engine)
        assert await asyncio.wait_for(self.worker().run_once(), 5) is True

    def ctx(self, job_id: uuid.UUID) -> Any:
        queue = queue_cls()(self.engine, "direct", 300)
        return mod("app.workers.queue").JobContext(job_id, self.c.workspace_id, 1, queue)


@pytest.fixture(autouse=True)
async def isolate(committed: Committed) -> None:
    """The tick and the worker see the whole database: park everything left by other tests, so
    counts and claims are this test's alone (lessons: helper jobs are marked finished)."""
    await sql(
        committed.engine,
        "UPDATE jobs SET status = 'succeeded' WHERE status IN ('queued', 'running')",
    )
    await sql(
        committed.engine,
        "UPDATE posts SET status = 'rejected' "
        "WHERE status IN ('approved', 'scheduled', 'publishing')",
    )


@pytest.fixture
def storage(tmp_path: Path) -> Any:
    return mod("app.providers.storage.local").LocalDiskStorage(tmp_path, signing_key=b"k" * 32)


@pytest.fixture
def rig(committed: Committed, storage: Any) -> Rig:
    return Rig(committed, storage)


async def claimed(r: Rig, **seed: Any) -> tuple[SeededPost, uuid.UUID]:
    """A post with a past slot, scheduled and claimed by one tick; returns it and its job id."""
    s = await r.seed(starts_in=PAST, **seed)
    assert await r.tick() == counts(scheduled=1, claimed=1)
    job_id = (await post_row(r.engine, s.post_id))["publish_job_id"]
    assert job_id is not None
    return s, job_id


class Api:
    def __init__(self, client: httpx.AsyncClient, c: Committed) -> None:
        self.client, self.c = client, c

    async def attempts(self, post_id: Any, role: str = "viewer") -> httpx.Response:
        token = await self.c.sign_in(role)
        return await self.client.get(f"/v1/posts/{post_id}/attempts", headers=as_(token))


@pytest.fixture
async def api(committed: Committed, tmp_path: Path) -> AsyncIterator[tuple[Api, Any]]:
    """The app and the handler share one LocalDiskStorage (app.state.storage serves its signed
    URLs, get_storage is overridden with it)."""
    app = make_app(storage_local_root=tmp_path / "store", storage_signing_key="s" * 32)
    storage = app.state.storage

    async def db() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(committed.engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[mod("app.db.session").get_db] = db
    app.dependency_overrides[mod("app.api.assets").get_storage] = lambda: storage
    async with client_for(app) as client:
        client.base_url = httpx.URL("https://test")
        yield Api(client, committed), storage


class TestFR_H2:
    async def test_fr_h2_15_media_uses_the_platform_rendition(
        self, committed: Committed, rig: Rig
    ) -> None:
        keys = mod("app.providers.storage.keys")
        s, _ = await claimed(rig, platforms=("instagram", "facebook"))
        await rig.run_once()
        media = {spec.platform: spec.media for spec, _ in rig.fake.published.values()}
        ws = committed.workspace_id
        assert media["instagram"].key == keys.asset_key(ws, s.brand_id, s.renditions["4:5"], "png")
        assert media["facebook"].key == keys.asset_key(ws, s.brand_id, s.renditions["1:1"], "png")
        assert (media["instagram"].content_type, media["instagram"].ext) == ("image/png", "png")

    async def test_fr_h2_15_no_rendition_uses_the_original(
        self, committed: Committed, rig: Rig
    ) -> None:
        keys = mod("app.providers.storage.keys")
        s, _ = await claimed(rig, renditions=())
        await rig.run_once()
        [(spec, _)] = rig.fake.published.values()
        assert spec.media.key == keys.asset_key(
            committed.workspace_id, s.brand_id, s.asset_id, "png"
        )

    async def test_fr_h2_15_no_asset_means_no_media(self, rig: Rig) -> None:
        await claimed(rig, asset=False)
        await rig.run_once()
        [(spec, _)] = rig.fake.published.values()
        assert spec.media is None

    async def test_fr_h2_18_export_end_to_end(
        self, committed: Committed, api: tuple[Api, Any]
    ) -> None:
        client, storage = api
        r = Rig(committed, storage)
        r.route(**{p: export_publisher(storage) for p in PLATFORMS})
        s, _ = await claimed(r)
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "exported"
        response = await client.attempts(s.post_id)
        assert response.status_code == 200, response.text
        [item] = response.json()["items"]
        assert item["status"] == "succeeded"
        assert item["export_url"]
        download = await client.client.get(request_target(item["export_url"]))
        assert download.status_code == 200
        assert download.headers["content-type"] == "application/zip"
        zf = zipfile.ZipFile(io.BytesIO(download.content))
        assert zf.namelist() == ["caption.txt", "post.json", "media.png"]
        assert zf.read("caption.txt") == s.captions["instagram"].encode()


class TestFR_H3:
    # AC 6: schedule and claim
    async def test_fr_h3_6_future_slot_is_scheduled_not_claimed(
        self, committed: Committed, rig: Rig
    ) -> None:
        s = await rig.seed()
        assert await rig.tick() == counts(scheduled=1)
        post = await post_row(rig.engine, s.post_id)
        assert post["status"] == "scheduled"
        assert post["publish_at"] == s.starts_at
        assert post["publish_round"] == 1
        assert post["publish_job_id"] is None
        assert await publish_jobs(rig.engine, committed.workspace_id) == []

    async def test_fr_h3_6_past_slot_is_claimed_in_the_same_tick(
        self, committed: Committed, rig: Rig
    ) -> None:
        s = await rig.seed(starts_in=PAST)
        assert await rig.tick() == counts(scheduled=1, claimed=1)
        post = await post_row(rig.engine, s.post_id)
        assert post["status"] == "publishing"
        [job] = await publish_jobs(rig.engine, committed.workspace_id)
        assert job["max_attempts"] == 3
        assert job["id"] == post["publish_job_id"]
        assert job["payload"] == {"post_id": str(s.post_id)}
        assert job["dedupe_key"] is None

    # Review K1 (round 1): export-ahead keeps the 10-minute undo window before it claims.
    async def test_fr_h3_6_export_routing_claims_after_the_undo_window(
        self, rig: Rig, storage: Any
    ) -> None:
        rig.route(**{p: export_publisher(storage) for p in PLATFORMS})
        s = await rig.seed()
        clock = await one(rig.engine, "SELECT now() AS t")
        assert clock is not None
        assert await rig.tick() == counts(scheduled=1)
        post = await post_row(rig.engine, s.post_id)
        assert post["status"] == "scheduled"
        wait = post["publish_at"] - clock["t"]
        assert timedelta(minutes=10) <= wait < timedelta(minutes=10, seconds=5)
        undo_window = mod("app.services.publishing").UNDO_WINDOW
        assert undo_window == timedelta(minutes=10)
        assert await rig.tick() == counts()  # still inside the window
        await make_due(rig.engine, s.post_id)  # the window has passed
        assert await rig.tick() == counts(claimed=1)
        assert (await post_row(rig.engine, s.post_id))["status"] == "publishing"

    async def test_fr_h3_6_export_routing_claims_at_a_slot_inside_the_window(
        self, rig: Rig, storage: Any
    ) -> None:
        rig.route(**{p: export_publisher(storage) for p in PLATFORMS})
        s = await rig.seed(starts_in=timedelta(minutes=5))
        assert await rig.tick() == counts(scheduled=1)
        assert (await post_row(rig.engine, s.post_id))["publish_at"] == s.starts_at

    @pytest.mark.parametrize(
        ("platforms", "connected", "ahead"),
        [
            (("linkedin",), (), True),
            (("linkedin",), ("instagram",), True),
            (("linkedin",), ("linkedin",), False),
            (("instagram",), (), False),  # may still be connected before the slot
            (("instagram", "linkedin"), ("instagram",), False),
        ],
    )
    async def test_fr_h8_linkedin_exports_ahead_of_the_slot_until_it_is_connected(
        self, platforms: tuple[str, ...], connected: tuple[str, ...], ahead: bool, rig: Rig
    ) -> None:
        publishers = mod("app.providers.publishers")
        rig.route(**publishers.build_publishers(Settings(_env_file=None), rig.storage))
        s = await rig.seed(platforms=platforms)
        await link_brand(rig.engine, rig.c.workspace_id, s.brand_id, connected)
        assert await rig.tick() == counts(scheduled=1)
        due = (await post_row(rig.engine, s.post_id))["publish_at"]
        assert (due < s.starts_at - timedelta(days=1)) is ahead
        assert ahead or due == s.starts_at

    @pytest.mark.parametrize("now_pressed", [False, True])
    async def test_fr_h8_linkedin_connected_after_scheduling_waits_for_the_slot(
        self, now_pressed: bool, rig: Rig
    ) -> None:
        publishers = mod("app.providers.publishers")
        rig.route(**publishers.build_publishers(Settings(_env_file=None), rig.storage))
        s = await rig.seed(platforms=("linkedin",))
        assert await rig.tick() == counts(scheduled=1)
        await link_brand(rig.engine, rig.c.workspace_id, s.brand_id, ("linkedin",))
        await make_due(rig.engine, s.post_id)
        if now_pressed:  # someone asks for it before its slot
            async with AsyncSession(rig.engine) as db:
                await mod("app.services.publish_now").publish_now(
                    db, rig.c.workspace_id, s.post_id, confirm_unknown=False
                )
        assert await rig.tick() == counts(claimed=1)
        await rig.run_once()
        post = await post_row(rig.engine, s.post_id)
        attempts = await attempts_of(rig.engine, s.post_id)
        if now_pressed:
            assert (post["status"], attempts[0]["via_aggregator"]) == ("published", True)
        else:
            assert (post["status"], post["publish_at"]) == ("scheduled", s.starts_at)
            assert attempts == []
            await sql(
                rig.engine,
                "UPDATE calendar_slots SET starts_at = now() - interval '1 second'"
                " WHERE id = (SELECT slot_id FROM posts WHERE id = :p)",
                p=s.post_id,
            )
            await make_due(rig.engine, s.post_id)
            assert await rig.tick() == counts(claimed=1)
            await rig.run_once()
            assert (await post_row(rig.engine, s.post_id))["status"] == "published"

    async def test_fr_h3_6_claim_takes_at_most_100_posts(
        self, committed: Committed, rig: Rig
    ) -> None:
        s = await rig.seed(starts_in=PAST)
        await sql(
            rig.engine,
            "WITH slots AS ("
            " INSERT INTO calendar_slots (id, workspace_id, brand_id, platform, starts_at, pillar,"
            " format, idea, why_now, cites_kind, cites_label)"
            " SELECT gen_random_uuid(), :w, :b, 'instagram', now() - interval '1 day', 'p',"
            " 'image', 'i', 'w', 'season', 'winter' FROM generate_series(1, 100) RETURNING id)"
            " INSERT INTO posts (id, workspace_id, brand_id, slot_id, status, publish_at)"
            " SELECT gen_random_uuid(), :w, :b, id, 'scheduled', now() - interval '1 second'"
            " FROM slots",
            w=committed.workspace_id,
            b=s.brand_id,
        )
        await sql(rig.engine, "UPDATE posts SET status = 'scheduled' WHERE id = :i", i=s.post_id)
        await make_due(rig.engine, s.post_id)
        assert await rig.tick() == counts(claimed=100)
        assert await rig.tick() == counts(claimed=1)
        assert len(await publish_jobs(rig.engine, committed.workspace_id)) == 101

    # AC 7: the publish itself
    async def test_fr_h3_7_one_run_publishes_with_the_first_key(self, rig: Rig) -> None:
        s, job_id = await claimed(rig, platforms=("facebook",))
        variant = s.variants["facebook"]
        with capture_logs() as logs:
            await rig.run_once()
        key = f"{variant}:1"
        assert rig.fake.calls == [("facebook", key)]
        post = await post_row(rig.engine, s.post_id)
        assert post["status"] == "published"
        [attempt] = await attempts_of(rig.engine, s.post_id)
        remote_id = remote_id_of(key)
        url = f"https://fake-publisher.invalid/facebook/{remote_id}"
        assert attempt["status"] == "succeeded"
        assert (attempt["remote_id"], attempt["url"]) == (remote_id, url)
        assert (attempt["attempt_no"], attempt["round"]) == (1, 1)
        assert attempt["idempotency_key"] == key
        assert attempt["post_variant_id"] == variant
        assert attempt["platform"] == "facebook"
        assert attempt["job_id"] == job_id == post["publish_job_id"]
        assert attempt["finished_at"] is not None
        published = [e for e in logs if e["event"] == "post_published"]
        assert len(published) == 1
        assert str(published[0]["post_id"]) == str(s.post_id)
        assert published[0]["platform"] == "facebook"
        assert published[0]["attempt_no"] == 1
        assert (
            leaks(logs, s.captions["facebook"], s.texts["facebook"], s.links["facebook"], url) == []
        )
        assert (await job_row(rig.engine, job_id))["result"]["outcome"] == "published"

    # AC 8: the two-worker race
    async def test_fr_h3_8a_second_tick_claims_nothing(
        self, committed: Committed, rig: Rig
    ) -> None:
        s = await rig.seed(starts_in=PAST)
        assert (await rig.tick())["claimed"] == 1
        assert (await rig.tick())["claimed"] == 0
        assert len(await publish_jobs(rig.engine, committed.workspace_id)) == 1
        await rig.run_once()
        assert len(rig.fake.calls) == 1
        assert [a["status"] for a in await attempts_of(rig.engine, s.post_id)] == ["succeeded"]
        assert (await post_row(rig.engine, s.post_id))["status"] == "published"

    async def test_fr_h3_8b_a_locked_post_is_skipped_without_blocking(
        self, committed: Committed, rig: Rig
    ) -> None:
        s = await rig.seed(starts_in=PAST, status="scheduled")
        await make_due(rig.engine, s.post_id)
        async with rig.engine.connect() as holder:
            await holder.begin()
            await holder.execute(
                text("SELECT id FROM posts WHERE id = :i FOR UPDATE"), {"i": s.post_id}
            )
            assert await rig.tick() == counts()  # tick B: skip_locked, never waits
            await holder.rollback()
        assert await rig.tick() == counts(claimed=1)  # tick A
        assert len(await publish_jobs(rig.engine, committed.workspace_id)) == 1
        await rig.run_once()
        assert len(rig.fake.calls) == 1
        assert [a["status"] for a in await attempts_of(rig.engine, s.post_id)] == ["succeeded"]
        assert (await post_row(rig.engine, s.post_id))["status"] == "published"

    async def test_fr_h3_8c_second_worker_finds_nothing_while_the_first_publishes(
        self, committed: Committed, storage: Any
    ) -> None:
        gate = asyncio.Event()
        r = Rig(committed, storage, gate=gate)
        s, _ = await claimed(r)
        worker_a, worker_b = r.worker(worker_id="worker-a"), r.worker(worker_id="worker-b")
        task = asyncio.create_task(worker_a.run_once())
        try:
            await asyncio.wait_for(r.fake.entered.wait(), 5)
            assert await asyncio.wait_for(worker_b.run_once(), 5) is False
        finally:
            gate.set()
        assert await asyncio.wait_for(task, 5) is True
        assert len(await publish_jobs(r.engine, committed.workspace_id)) == 1
        assert len(r.fake.calls) == 1
        assert [a["status"] for a in await attempts_of(r.engine, s.post_id)] == ["succeeded"]
        assert (await post_row(r.engine, s.post_id))["status"] == "published"

    # AC 12: reconcile branches
    async def test_fr_h3_12_a_held_publish_lock_defers_reconcile(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage, fail_before=[RuntimeError()])
        s, job_id = await claimed(r)
        await r.run_once()  # the attempt is left publishing
        await sql(r.engine, "UPDATE jobs SET status = 'succeeded' WHERE id = :i", i=job_id)
        lock = f"publish:{s.post_id}"
        async with r.engine.connect() as holder:
            await holder.execute(
                text("SELECT pg_advisory_lock(hashtextextended(:k, 0))"), {"k": lock}
            )
            await holder.commit()
            assert (await r.tick())["reconciled"] == 0
            assert (await post_row(r.engine, s.post_id))["status"] == "publishing"
            assert [a["status"] for a in await attempts_of(r.engine, s.post_id)] == ["publishing"]
            await holder.execute(
                text("SELECT pg_advisory_unlock(hashtextextended(:k, 0))"), {"k": lock}
            )
            await holder.commit()
        assert (await r.tick())["reconciled"] == 1
        assert (await post_row(r.engine, s.post_id))["publish_recoveries"] == 1

    async def test_fr_h3_12_no_job_goes_back_to_scheduled_and_is_claimed(self, rig: Rig) -> None:
        s = await rig.seed(starts_in=PAST, status="publishing")
        await make_due(rig.engine, s.post_id)
        assert await rig.tick() == counts(reconciled=1, claimed=1)
        post = await post_row(rig.engine, s.post_id)
        assert post["status"] == "publishing"
        assert post["publish_job_id"] is not None
        assert post["publish_recoveries"] == 1
        assert post["failure_reason"] is None
        assert await attempts_of(rig.engine, s.post_id) == []

    async def test_fr_h3_12_a_cancelled_job_fails_the_post(self, rig: Rig) -> None:
        s, job_id = await claimed(rig)
        await sql(rig.engine, "UPDATE jobs SET status = 'cancelled' WHERE id = :i", i=job_id)
        assert await rig.tick() == counts(reconciled=1)
        post = await post_row(rig.engine, s.post_id)
        assert post["status"] == "failed"
        assert post["failure_reason"] == "Publishing was cancelled."
        assert await attempts_of(rig.engine, s.post_id) == []

    async def test_fr_h3_12_a_running_job_is_left_alone(self, rig: Rig) -> None:
        s, job_id = await claimed(rig)
        await sql(
            rig.engine,
            "UPDATE jobs SET status = 'running', attempts = 1, locked_by = 'elsewhere', "
            "locked_until = now() + interval '1 hour' WHERE id = :i",
            i=job_id,
        )
        assert await rig.tick() == counts()
        post = await post_row(rig.engine, s.post_id)
        assert (post["status"], post["publish_job_id"]) == ("publishing", job_id)
        assert post["publish_recoveries"] == 0

    # AC 16: multi-variant posts
    async def test_fr_h3_16a_a_live_variant_is_never_sent_again(
        self, committed: Committed, storage: Any
    ) -> None:
        facebook = fake_publisher(fail_before=[publish_error("rate_limited", "Slow down.", True)])
        r = Rig(committed, storage).route(facebook=facebook)
        s, first_job = await claimed(r, platforms=("instagram", "facebook"))
        await r.run_once()
        # Partly live, so never back to `scheduled` (an undo could reopen it): it stays
        # publishing under a new job due after the first retry delay (028 contract, round 2).
        post = await post_row(r.engine, s.post_id)
        assert post["status"] == "publishing"
        retry_job = post["publish_job_id"]
        assert retry_job not in (None, first_job)
        failed = (await attempts_of(r.engine, s.post_id))[-1]
        job = await job_row(r.engine, retry_job)
        assert job["run_after"] - failed["finished_at"] == timedelta(seconds=60)
        assert post["publish_at"] == job["run_after"]
        assert (job["status"], job["max_attempts"]) == ("queued", 3)
        assert (await job_row(r.engine, first_job))["result"]["outcome"] == "retry_scheduled"
        assert await r.tick() == counts()
        assert await asyncio.wait_for(r.worker().run_once(), 5) is False  # not due yet
        await requeue_now(r.engine, retry_job)
        await r.run_once()
        assert r.fake.calls == [("instagram", f"{s.variants['instagram']}:1")]
        fb = s.variants["facebook"]
        assert facebook.calls == [("facebook", f"{fb}:1"), ("facebook", f"{fb}:2")]
        assert (await post_row(r.engine, s.post_id))["status"] == "published"
        got = [
            (a["platform"], a["attempt_no"], a["status"])
            for a in await attempts_of(r.engine, s.post_id)
        ]
        assert got == [
            ("instagram", 1, "succeeded"),
            ("facebook", 1, "failed"),
            ("facebook", 2, "succeeded"),
        ]

    async def test_fr_h3_16b_a_permanent_failure_keeps_the_live_variant(
        self, committed: Committed, storage: Any
    ) -> None:
        facebook = fake_publisher(
            fail_before=[publish_error("account_suspended", "Suspended.", False)]
        )
        r = Rig(committed, storage).route(facebook=facebook)
        s, _ = await claimed(r, platforms=("instagram", "facebook"))
        await r.run_once()
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == ("failed", "Suspended.")
        ig = [a for a in await attempts_of(r.engine, s.post_id) if a["platform"] == "instagram"]
        assert [a["status"] for a in ig] == ["succeeded"]
        assert ig[0]["remote_id"] == remote_id_of(f"{s.variants['instagram']}:1")

    async def test_fr_h3_16c_any_export_makes_the_post_exported(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage).route(facebook=export_publisher(storage))
        s, _ = await claimed(r, platforms=("instagram", "facebook"))
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "exported"
        statuses = {a["platform"]: a["status"] for a in await attempts_of(r.engine, s.post_id)}
        assert statuses == {"instagram": "succeeded", "facebook": "succeeded"}

    # AC 17: undo safety
    async def test_fr_h3_17_an_undone_post_is_not_claimed_and_reapproval_rederives(
        self, committed: Committed, rig: Rig
    ) -> None:
        s = await rig.seed()
        assert await rig.tick() == counts(scheduled=1)
        await sql(
            rig.engine,
            "UPDATE posts SET status = 'needs_review', publish_at = now() - interval '1 second', "
            "failure_reason = 'stale' WHERE id = :i",
            i=s.post_id,
        )
        assert await rig.tick() == counts()
        assert await publish_jobs(rig.engine, committed.workspace_id) == []
        assert await attempts_of(rig.engine, s.post_id) == []
        await sql(rig.engine, "UPDATE posts SET status = 'approved' WHERE id = :i", i=s.post_id)
        assert await rig.tick() == counts(scheduled=1)
        post = await post_row(rig.engine, s.post_id)
        assert post["status"] == "scheduled"
        assert post["publish_round"] == 2
        assert post["publish_at"] == s.starts_at
        assert post["publish_job_id"] is None
        assert post["failure_reason"] is None

    async def test_fr_h3_17_a_job_for_an_undone_post_is_skipped(self, rig: Rig) -> None:
        s, job_id = await claimed(rig)
        await sql(rig.engine, "UPDATE posts SET status = 'needs_review' WHERE id = :i", i=s.post_id)
        await rig.run_once()
        assert (await job_row(rig.engine, job_id))["result"]["outcome"] == "skipped"
        assert (await post_row(rig.engine, s.post_id))["status"] == "needs_review"
        assert await attempts_of(rig.engine, s.post_id) == []
        assert rig.fake.calls == []

    async def test_fr_h3_17_a_late_run_never_overwrites_a_settled_post(
        self, committed: Committed, storage: Any
    ) -> None:
        gate = asyncio.Event()
        r = Rig(committed, storage, gate=gate)
        s, job_id = await claimed(r)
        task = asyncio.create_task(r.worker().run_once())
        try:
            await asyncio.wait_for(r.fake.entered.wait(), 5)
            await sql(
                r.engine,
                "UPDATE posts SET status = 'failed', failure_reason = 'by hand' WHERE id = :i",
                i=s.post_id,
            )
        finally:
            gate.set()
        assert await asyncio.wait_for(task, 5) is True
        assert (await job_row(r.engine, job_id))["result"]["outcome"] == "skipped"
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == ("failed", "by hand")

    # AC 19: worker tick
    async def test_fr_h3_19_one_tick_per_interval(self, committed: Committed) -> None:
        calls: list[Any] = []
        first = asyncio.Event()

        async def recording(engine: AsyncEngine) -> dict[str, int]:
            calls.append(engine)
            first.set()
            return counts()

        worker = make_worker(committed.engine, handlers={}, tick=recording, tick_interval=3600)
        task = asyncio.create_task(worker.run())
        try:
            await asyncio.wait_for(first.wait(), 5)
        finally:
            worker.stop()
            await asyncio.wait_for(task, 5)
        assert calls == [committed.engine]

    async def test_fr_h3_19_interval_zero_keeps_ticking(self, committed: Committed) -> None:
        calls: list[Any] = []
        twice = asyncio.Event()

        async def recording(engine: AsyncEngine) -> dict[str, int]:
            calls.append(engine)
            if len(calls) >= 2:
                twice.set()
            return counts()

        worker = make_worker(committed.engine, handlers={}, tick=recording, tick_interval=0)
        task = asyncio.create_task(worker.run())
        try:
            await asyncio.wait_for(twice.wait(), 5)
        finally:
            worker.stop()
            await asyncio.wait_for(task, 5)
        assert len(calls) >= 2

    async def test_fr_h3_19_a_failing_tick_is_logged_and_jobs_still_run(
        self, committed: Committed
    ) -> None:
        async def boom(engine: AsyncEngine) -> dict[str, int]:
            raise RuntimeError("tick broke")

        with capture_logs() as logs:
            worker = make_worker(committed.engine, tick=boom, tick_interval=3600)
            task = asyncio.create_task(worker.run())
            try:
                job_id = await add_job(committed.engine, committed.workspace_id)
                await wait_for_status(committed.engine, job_id, "succeeded", timeout=5)
            finally:
                worker.stop()
                await asyncio.wait_for(task, 5)
        failed = [e for e in logs if e["event"] == "scheduler_tick_failed"]
        assert failed
        assert failed[0]["error"] == "RuntimeError"

    async def test_fr_h3_19_run_once_never_ticks(self, committed: Committed) -> None:
        calls: list[Any] = []

        async def recording(engine: AsyncEngine) -> dict[str, int]:
            calls.append(engine)
            return counts()

        worker = make_worker(committed.engine, handlers={}, tick=recording, tick_interval=0)
        assert await worker.run_once() is False
        assert calls == []


class TestNFR_R2:
    # AC 9: busy and skipped
    async def test_nfr_r2_9_a_second_run_on_the_same_post_is_busy(
        self, committed: Committed, storage: Any
    ) -> None:
        gate = asyncio.Event()
        r = Rig(committed, storage, gate=gate)
        s, job_id = await claimed(r)
        payload = {"post_id": str(s.post_id)}
        first = asyncio.create_task(r.handler(r.ctx(job_id), payload))
        try:
            await asyncio.wait_for(r.fake.entered.wait(), 5)
            with pytest.raises(mod("app.core.errors").AppError) as caught:
                await asyncio.wait_for(r.handler(r.ctx(job_id), payload), 5)
            assert caught.value.code == "publish_busy"
            assert caught.value.status == 409
        finally:
            gate.set()
        result = await asyncio.wait_for(first, 5)
        assert result["outcome"] == "published"
        assert len(r.fake.calls) == 1
        assert len(await attempts_of(r.engine, s.post_id)) == 1

    @pytest.mark.parametrize("case", ["deleted", "scheduled", "failed", "other_job"])
    async def test_nfr_r2_9_skipped_runs_write_nothing(
        self, case: str, committed: Committed, rig: Rig
    ) -> None:
        s, job_id = await claimed(rig)
        if case == "deleted":
            await sql(rig.engine, "DELETE FROM posts WHERE id = :i", i=s.post_id)
        elif case == "other_job":
            job_id = await add_job(rig.engine, committed.workspace_id, "publish")
            await sql(rig.engine, "UPDATE jobs SET status = 'succeeded' WHERE id = :i", i=job_id)
        else:
            await sql(rig.engine, f"UPDATE posts SET status = '{case}' WHERE id = :i", i=s.post_id)  # noqa: S608
        before = await one(
            rig.engine,
            "SELECT status, updated_at, publish_job_id FROM posts WHERE id = :i",
            i=s.post_id,
        )
        result = await rig.handler(rig.ctx(job_id), {"post_id": str(s.post_id)})
        assert set(result) == {"outcome", "post_id"}
        assert (result["outcome"], str(result["post_id"])) == ("skipped", str(s.post_id))
        after = await one(
            rig.engine,
            "SELECT status, updated_at, publish_job_id FROM posts WHERE id = :i",
            i=s.post_id,
        )
        assert after == before
        assert await attempts_of(rig.engine, s.post_id) == []
        assert rig.fake.calls == []

    # AC 10: crash after the platform accepted
    async def test_nfr_r2_10_a_crash_after_accept_is_resolved_with_the_same_key(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage, fail_after=[RuntimeError()])
        s, job_id = await claimed(r)
        await r.run_once()
        assert [a["status"] for a in await attempts_of(r.engine, s.post_id)] == ["publishing"]
        assert (await job_row(r.engine, job_id))["status"] == "queued"
        await requeue_now(r.engine, job_id)
        await r.run_once()
        job = await job_row(r.engine, job_id)
        assert (job["status"], job["attempts"]) == ("succeeded", 2)
        key = f"{s.variants['instagram']}:1"
        assert r.fake.calls == [("instagram", key)] * 2
        assert len(r.fake.published) == 1
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert attempt["status"] == "succeeded"
        assert attempt["remote_id"] == remote_id_of(key) == r.fake.published[key][1].remote_id
        assert (await post_row(r.engine, s.post_id))["status"] == "published"

    async def test_nfr_r2_10_without_idempotency_the_post_fails_in_doubt(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage, idempotent=False, fail_after=[RuntimeError()])
        s, job_id = await claimed(r)
        await r.run_once()
        await requeue_now(r.engine, job_id)
        await r.run_once()
        assert len(r.fake.calls) == 1
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert attempt["status"] == "unknown"
        assert (attempt["error_code"], attempt["error_message"]) == ("outcome_unknown", IN_DOUBT_IG)
        assert attempt["finished_at"] is not None
        assert mod("app.services.publishing").IN_DOUBT.format(name="Instagram") == IN_DOUBT_IG
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == ("failed", IN_DOUBT_IG)

    # AC 11: recovery from a dead job
    async def test_nfr_r2_11_a_dead_job_is_recovered_with_the_same_key(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage, fail_before=[RuntimeError()] * 3)
        s, job_id = await claimed(r)
        for _ in range(3):
            await r.run_once()
            await requeue_now(r.engine, job_id)
        assert (await job_row(r.engine, job_id))["status"] == "dead"
        key = f"{s.variants['instagram']}:1"
        assert r.fake.calls == [("instagram", key)] * 3
        # In doubt, so it stays publishing with a new job, never `scheduled` (round 2).
        assert await r.tick() == counts(reconciled=1)
        post = await post_row(r.engine, s.post_id)
        assert post["status"] == "publishing"
        assert post["publish_recoveries"] == 1
        assert post["publish_job_id"] not in (None, job_id)
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "published"
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["attempt_no"], attempt["status"]) == (1, "succeeded")
        assert r.fake.calls == [("instagram", key)] * 4

    async def test_nfr_r2_11_exhausted_recoveries_fail_in_doubt(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage, fail_before=[RuntimeError()])
        s, job_id = await claimed(r)
        await r.run_once()
        await sql(r.engine, "UPDATE jobs SET status = 'dead' WHERE id = :i", i=job_id)
        await sql(r.engine, "UPDATE posts SET publish_recoveries = 3 WHERE id = :i", i=s.post_id)
        assert await r.tick() == counts(reconciled=1)
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == ("failed", IN_DOUBT_IG)
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["error_code"]) == ("unknown", "outcome_unknown")
        assert attempt["finished_at"] is not None

    # Round 2 (028 contract): a possibly live post never goes back to `scheduled`.
    async def test_nfr_r2_a_dead_job_after_accept_stays_publishing_and_resends_the_key(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage, fail_after=[RuntimeError()] * 3)
        s, job_id = await claimed(r)
        for _ in range(3):
            await r.run_once()
            await requeue_now(r.engine, job_id)
        assert (await job_row(r.engine, job_id))["status"] == "dead"
        assert await r.tick() == counts(reconciled=1)
        post = await post_row(r.engine, s.post_id)
        assert post["status"] == "publishing"
        assert (await job_row(r.engine, post["publish_job_id"]))["status"] == "queued"
        await r.run_once()
        key = f"{s.variants['instagram']}:1"
        assert r.fake.calls == [("instagram", key)] * 4
        assert len(r.fake.published) == 1
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["remote_id"]) == ("succeeded", remote_id_of(key))
        assert (await post_row(r.engine, s.post_id))["status"] == "published"

    # Review C1 (round 1): an error on an in-doubt re-send never opens a new key.
    async def test_nfr_r2_a_retryable_error_on_a_resend_keeps_the_key(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage, fail_after=[RuntimeError()])
        s, job_id = await claimed(r)
        await r.run_once()  # accepted, then the worker crashed: attempt 1 in doubt
        r.fake.fail_before.append(publish_error("rate_limited", "Slow down.", True))
        await requeue_now(r.engine, job_id)
        await r.run_once()  # the re-send of key :1 is rate limited
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert attempt["status"] == "publishing"
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["publish_recoveries"]) == ("publishing", 1)
        retry_job = await job_row(r.engine, post["publish_job_id"])
        assert retry_job["run_after"] == post["publish_at"]
        assert (await job_row(r.engine, job_id))["result"]["outcome"] == "retry_scheduled"
        await requeue_now(r.engine, retry_job["id"])
        await r.run_once()
        key = f"{s.variants['instagram']}:1"
        assert r.fake.calls == [("instagram", key)] * 3
        assert len(r.fake.published) == 1
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert attempt["status"] == "succeeded"
        assert (await post_row(r.engine, s.post_id))["status"] == "published"

    @pytest.mark.parametrize("case", ["permanent", "recoveries_exhausted"])
    async def test_nfr_r2_a_resend_that_cannot_retry_ends_unknown(
        self, case: str, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage, fail_after=[RuntimeError()])
        s, job_id = await claimed(r)
        await r.run_once()
        retryable = case == "recoveries_exhausted"
        r.fake.fail_before.append(publish_error("refused", "Refused.", retryable))
        if retryable:
            await sql(
                r.engine, "UPDATE posts SET publish_recoveries = 3 WHERE id = :i", i=s.post_id
            )
        await requeue_now(r.engine, job_id)
        await r.run_once()
        assert len(r.fake.calls) == 2
        assert len(r.fake.published) == 1
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["error_code"]) == ("unknown", "outcome_unknown")
        assert attempt["error_message"] == IN_DOUBT_IG
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == ("failed", IN_DOUBT_IG)

    # Review C3 (round 1): a re-send still refuses a deleted image.
    async def test_nfr_r2_a_resend_refuses_a_deleted_image(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage, fail_after=[RuntimeError()])
        s, job_id = await claimed(r)  # the 4:5 rendition itself is not deleted
        await r.run_once()
        await sql(r.engine, "UPDATE assets SET deleted_at = now() WHERE id = :i", i=s.asset_id)
        await requeue_now(r.engine, job_id)
        await r.run_once()
        assert len(r.fake.calls) == 1
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["error_code"]) == ("unknown", "outcome_unknown")
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == (
            "failed",
            "The image for Instagram was deleted.",
        )

    async def test_nfr_r2_a_post_without_variants_fails(self, rig: Rig) -> None:
        s, job_id = await claimed(rig)
        await sql(rig.engine, "DELETE FROM post_variants WHERE post_id = :i", i=s.post_id)
        await rig.run_once()
        post = await post_row(rig.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == (
            "failed",
            "The post has nothing to publish.",
        )
        assert (await job_row(rig.engine, job_id))["result"]["outcome"] == "failed"
        assert rig.fake.calls == []


class TestFR_H4:
    # AC 13: retries
    async def test_fr_h4_13_retryable_errors_back_off_then_fail(
        self, committed: Committed, storage: Any
    ) -> None:
        err = publish_error("rate_limited", "Slow down.", True)
        r = Rig(committed, storage, fail_before=[err] * 4)
        with capture_logs() as logs:
            s, _ = await claimed(r, platforms=("gbp",))
            for k, delay in enumerate((60, 300, 1800), start=1):
                job_id = (await post_row(r.engine, s.post_id))["publish_job_id"]
                await r.run_once()
                post = await post_row(r.engine, s.post_id)
                assert (post["status"], post["publish_job_id"]) == ("scheduled", None)
                attempt = (await attempts_of(r.engine, s.post_id))[-1]
                assert (attempt["attempt_no"], attempt["status"]) == (k, "failed")
                assert (attempt["error_code"], attempt["error_message"]) == (
                    "rate_limited",
                    "Slow down.",
                )
                assert post["publish_at"] - attempt["finished_at"] == timedelta(seconds=delay)
                job = await job_row(r.engine, job_id)
                assert (job["status"], job["result"]["outcome"]) == ("succeeded", "retry_scheduled")
                await make_due(r.engine, s.post_id)
                assert (await r.tick())["claimed"] == 1
            last_job = (await post_row(r.engine, s.post_id))["publish_job_id"]
            await r.run_once()
        post = await post_row(r.engine, s.post_id)
        assert post["status"] == "failed"
        assert post["failure_reason"] == "Google Business Profile kept failing: Slow down."
        assert (await job_row(r.engine, last_job))["result"]["outcome"] == "failed"
        attempts = await attempts_of(r.engine, s.post_id)
        variant = s.variants["gbp"]
        assert [a["attempt_no"] for a in attempts] == [1, 2, 3, 4]
        assert [a["idempotency_key"] for a in attempts] == [f"{variant}:{n}" for n in (1, 2, 3, 4)]
        assert len({a["job_id"] for a in attempts}) == 4
        assert [a["status"] for a in attempts] == ["failed"] * 4
        retries = [e["attempt_no"] for e in logs if e["event"] == "post_publish_retry"]
        failures = [e["attempt_no"] for e in logs if e["event"] == "post_publish_failed"]
        assert (retries, failures) == ([1, 2, 3], [4])
        assert leaks(logs, s.captions["gbp"], s.texts["gbp"], s.links["gbp"]) == []

    # AC 14: permanent errors and pre-checks
    async def assert_failed_once(self, r: Rig, s: SeededPost, code: str, message: str) -> None:
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["attempt_no"]) == ("failed", 1)
        assert (attempt["error_code"], attempt["error_message"]) == (code, message)
        assert attempt["finished_at"] is not None
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == ("failed", message)

    async def test_fr_h4_14_a_permanent_error_fails_at_once(
        self, committed: Committed, storage: Any
    ) -> None:
        err = publish_error("account_suspended", "The account is suspended.", False)
        r = Rig(committed, storage, fail_before=[err])
        s, job_id = await claimed(r)
        await r.run_once()
        await self.assert_failed_once(r, s, "account_suspended", "The account is suspended.")
        assert len(r.fake.calls) == 1
        assert (await job_row(r.engine, job_id))["result"]["outcome"] == "failed"

    async def test_fr_h4_14_validation_issues_fail_without_a_call(
        self, committed: Committed, storage: Any
    ) -> None:
        r = Rig(committed, storage, issues=["a", "b"])
        s, _ = await claimed(r)
        await r.run_once()
        await self.assert_failed_once(r, s, "validation_failed", "a; b")
        assert r.fake.calls == []

    async def test_fr_h4_14_block_flags_fail_without_a_call(self, rig: Rig) -> None:
        flags = [
            {"level": "warn", "code": "hashtag_count", "message": "m", "match": None},
            {"level": "block", "code": "no_visual", "message": "m", "match": None},
            {"level": "block", "code": "no_visual", "message": "m", "match": None},
        ]
        s, _ = await claimed(rig, flags=flags)
        await rig.run_once()
        message = "Blocked by brand-safety checks: no_visual"
        await self.assert_failed_once(rig, s, "validation_failed", message)
        assert rig.fake.calls == []

    async def test_fr_h4_14_a_deleted_image_fails_without_a_call(self, rig: Rig) -> None:
        s, _ = await claimed(rig, asset_deleted=True)
        await rig.run_once()
        message = "The image for Instagram was deleted."
        await self.assert_failed_once(rig, s, "validation_failed", message)
        assert rig.fake.calls == []


ITEM_KEYS = {
    "id",
    "platform",
    "attempt_no",
    "round",
    "status",
    "idempotency_key",
    "remote_id",
    "url",
    "export_url",
    "error",
    "started_at",
    "finished_at",
    "unpublished_at",
    "unpublishable",
}


def at(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


class TestFR_H6:
    async def test_fr_h6_20_viewer_reads_exported_and_failed_attempts(
        self, committed: Committed, api: tuple[Api, Any]
    ) -> None:
        client, storage = api
        facebook = fake_publisher(
            fail_before=[publish_error("account_suspended", "The account is suspended.", False)]
        )
        r = Rig(committed, storage).route(instagram=export_publisher(storage), facebook=facebook)
        s, _ = await claimed(r, platforms=("instagram", "facebook"))
        await r.run_once()
        response = await client.attempts(s.post_id, "viewer")
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) == {
            "status",
            "scheduled_for",
            "publish_at",
            "published_at",
            "failure_reason",
            "items",
        }
        assert (body["status"], body["failure_reason"]) == ("failed", "The account is suspended.")
        assert body["published_at"] is None
        items = body["items"]
        assert [(i["platform"], i["attempt_no"]) for i in items] == [
            ("instagram", 1),
            ("facebook", 1),
        ]
        assert all(set(i) == ITEM_KEYS for i in items)
        exported, failed = items
        assert exported["status"] == "succeeded"
        assert exported["error"] is None
        assert exported["export_url"]
        assert exported["idempotency_key"] == f"{s.variants['instagram']}:1"
        assert (exported["remote_id"], exported["url"], exported["round"]) == (None, None, 1)
        assert failed["status"] == "failed"
        assert failed["error"] == {
            "code": "account_suspended",
            "message": "The account is suspended.",
        }
        assert failed["export_url"] is None
        rows = await attempts_of(r.engine, s.post_id)
        assert [i["id"] for i in items] == [str(a["id"]) for a in rows]
        assert [at(i["started_at"]) for i in items] == [a["created_at"] for a in rows]
        assert [at(i["finished_at"]) for i in items] == [a["finished_at"] for a in rows]
        # No storage key in the body: only the signed URL carries one.
        without_url = response.text.replace(exported["export_url"], "")
        assert "ws/" not in without_url

    async def test_fr_h6_20_times_after_a_retried_then_succeeded_publish(
        self, committed: Committed, api: tuple[Api, Any]
    ) -> None:
        client, storage = api
        err = publish_error("rate_limited", "Slow down.", True)
        r = Rig(committed, storage, fail_before=[err])
        s, _ = await claimed(r)
        await r.run_once()
        await make_due(r.engine, s.post_id)
        assert (await r.tick())["claimed"] == 1
        await r.run_once()
        response = await client.attempts(s.post_id)
        assert response.status_code == 200, response.text
        body = response.json()
        post = await post_row(r.engine, s.post_id)
        rows = await attempts_of(r.engine, s.post_id)
        assert body["status"] == "published"
        assert body["failure_reason"] is None
        assert at(body["scheduled_for"]) == s.starts_at
        assert at(body["publish_at"]) == post["publish_at"]
        assert at(body["published_at"]) == rows[1]["finished_at"]
        assert [(i["platform"], i["attempt_no"], i["round"]) for i in body["items"]] == [
            ("instagram", 1, 1),
            ("instagram", 2, 1),  # retries stay in the round
        ]
        assert body["items"][0]["error"] == {"code": "rate_limited", "message": "Slow down."}
        assert body["items"][1]["error"] is None
        assert body["items"][1]["url"] == rows[1]["url"]
        assert body["items"][1]["export_url"] is None
        assert "ws/" not in response.text

    async def test_fr_h6_20_a_post_without_attempts_has_no_items(
        self, committed: Committed, api: tuple[Api, Any]
    ) -> None:
        client, storage = api
        s = await seed_post(committed.engine, committed.workspace_id, storage=storage)
        response = await client.attempts(s.post_id)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["items"] == []
        assert body["status"] == "approved"
        assert (body["publish_at"], body["published_at"]) == (None, None)
        assert at(body["scheduled_for"]) == s.starts_at

    async def test_fr_h6_20_foreign_unknown_and_malformed_ids_are_404(
        self, committed: Committed, api: tuple[Api, Any]
    ) -> None:
        client, _ = api
        async with other_workspace(committed) as ws:
            foreign = await seed_post(committed.engine, ws, asset=False)
            for ident in (foreign.post_id, uuid.uuid4(), "not-a-uuid"):
                response = await client.attempts(ident)
                assert response.status_code == 404, ident
                assert response.json()["error"]["code"] == "post_not_found"


# FR-I7: short links in published posts.
ORIGIN = "http://localhost:5110"  # the default link origin in tests
SHORT = r"[A-Za-z0-9_-]{11}"
TAGS = ["ramen", "tonkotsu"]  # seed_post's hashtags
UNREWRITABLE = [
    "https://[link",
    "https://ex.com:99999/",
    "https:///p",
    "https://u:p@ex.com/",
    "https://a..b/",
    "https://other.example/l/abcdefghijk",
]


class Recording(FakePublisher):
    """A FakePublisher that keeps (key, spec) for every publish call, not only the first per key."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.sent: list[tuple[str, PostSpec]] = []

    async def publish(self, spec: PostSpec, idempotency_key: str) -> PublishResult:
        self.sent.append((idempotency_key, spec))
        return await super().publish(spec, idempotency_key)


def sha(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()


def compose(platform: str, text: str, hashtags: list[str] | None = None) -> str:
    tags = TAGS if hashtags is None else hashtags
    out: str = mod("app.services.post_generation").compose(platform, text, tags)
    return out


def content(spec: PostSpec) -> tuple[str, str | None, str | None]:
    return spec.caption, spec.first_comment, spec.link


async def set_variant(engine: AsyncEngine, variant_id: uuid.UUID, **values: Any) -> None:
    assigns = ", ".join(f"{k} = :{k}" for k in values)
    statement = f"UPDATE post_variants SET {assigns} WHERE id = :i"  # noqa: S608
    await sql(engine, statement, i=variant_id, **values)


async def short_links(engine: AsyncEngine, variant_id: uuid.UUID) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT * FROM short_links WHERE post_variant_id = :v ORDER BY created_at, id"),
            {"v": variant_id},
        )
        return [dict(r._mapping) for r in result]


def recording_rig(c: Committed, storage: Any, **kwargs: Any) -> tuple[Rig, Recording]:
    rec = Recording(**kwargs)
    return Rig(c, storage).route(**{p: rec for p in PLATFORMS}), rec


def short(prefix: str = "", suffix: str = "", origin: str = ORIGIN) -> str:
    """A full-match pattern for prefix + a short URL on `origin` + suffix."""
    return f"{re.escape(prefix)}{re.escape(origin)}/l/{SHORT}{re.escape(suffix)}"


@pytest.fixture
def link_domain(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[str], None]]:
    """The default origin now; link_domain(value) sets APP_LINK_DOMAIN for what follows."""
    get_settings = mod("app.core.settings").get_settings
    monkeypatch.delenv("APP_LINK_DOMAIN", raising=False)
    monkeypatch.setenv("PUBLIC_API_URL", ORIGIN)
    get_settings.cache_clear()

    def change(value: str) -> None:
        monkeypatch.setenv("APP_LINK_DOMAIN", value)
        get_settings.cache_clear()

    yield change
    get_settings.cache_clear()


Domain = Callable[[str], None]
NEAR_LIMIT = "y" * (2200 - len("\n\n#ramen #tonkotsu") - len(" http://a.co")) + " http://a.co"


class TestFR_I7:
    # AC 1: the target, pinned
    async def test_fr_i7_1_targets_are_built_exactly(
        self, committed: Committed, storage: Any, link_domain: Domain
    ) -> None:
        r, rec = recording_rig(committed, storage)
        s, _ = await claimed(r, platforms=("facebook",), asset=False)
        await seed_profile(committed, s.brand_id, profile(name="Café Zoë & Co."))
        await sql(
            r.engine, "UPDATE brands SET timezone = 'Europe/Berlin' WHERE id = :i", i=s.brand_id
        )
        await sql(
            r.engine,
            "UPDATE calendar_slots SET starts_at = :t WHERE id = :i",
            t=datetime(2026, 1, 31, 23, 30, tzinfo=UTC),
            i=s.slot_id,
        )
        cases = {
            "https://ex.com/menu?a=1&utm_source=x#top": "https://ex.com/menu?a=1&{U}#top",
            "https://ex.com/p?a=&flag&b=a%2Bb+c&a=2&UTM_SOURCE=k&utm_medium=x#f": (
                "https://ex.com/p?a=&flag&b=a%2Bb+c&a=2&UTM_SOURCE=k&{U}#f"
            ),
            "https://ex.com": "https://ex.com?{U}",
            "https://ex.com/a\x7fb": "https://ex.com/a%7Fb?{U}",
            "https://café.example/menü": "https://xn--caf-dma.example/men%C3%BC?{U}",
            "https://ex.com:8443/x": "https://ex.com:8443/x?{U}",
            "HTTPS://EX.COM/A": "https://ex.com/A?{U}",
        }
        body = "\n".join(cases)
        fb = s.variants["facebook"]
        await set_variant(r.engine, fb, text=body, link=None)
        await r.run_once()
        utm = (
            "utm_source=facebook&utm_medium=social&utm_campaign=cafe-zoe-co-202602"
            f"&utm_content={s.post_id}"
        )
        found = {row["url_hash"]: row for row in await short_links(r.engine, fb)}
        assert len(found) == len(cases)
        for url, want in cases.items():
            assert found[sha(url)]["target_url"] == want.format(U=utm), url
        [(_, spec)] = rec.sent
        shortened = "\n".join(found[sha(url)]["short_url"] for url in cases)
        assert spec.caption == compose("facebook", shortened)
        assert spec.link is None

    # AC 2: what is left alone
    async def test_fr_i7_2_unrewritable_urls_stay_as_written(
        self, committed: Committed, storage: Any, link_domain: Domain
    ) -> None:
        r, rec = recording_rig(committed, storage)
        s, _ = await claimed(r, platforms=("facebook",), asset=False)
        fb = s.variants["facebook"]
        body = "Try " + " ".join(UNREWRITABLE) + " or www.ex.com."
        await set_variant(r.engine, fb, text=body, link=None)
        with capture_logs() as logs:
            await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "published"
        [(_, spec)] = rec.sent
        assert spec.caption == compose("facebook", body)
        assert await short_links(r.engine, fb) == []
        skipped = [e for e in logs if e["event"] == "link_not_shortened"]
        assert skipped
        assert {str(e["post_variant_id"]) for e in skipped} == {str(fb)}
        assert leaks(logs, *UNREWRITABLE) == []

    @pytest.mark.parametrize("name", [None, "東京ラーメン", "!!! --- ???"])
    async def test_fr_i7_2_slug_falls_back_to_brand(
        self, name: str | None, committed: Committed, storage: Any, link_domain: Domain
    ) -> None:
        r, _ = recording_rig(committed, storage)
        s, _ = await claimed(r, platforms=("facebook",), asset=False)
        if name is not None:
            await seed_profile(committed, s.brand_id, profile(name=name))
        fb = s.variants["facebook"]
        await set_variant(r.engine, fb, link="https://ex.com/a")
        await r.run_once()
        [row] = await short_links(r.engine, fb)
        month = s.starts_at.astimezone(UTC).strftime("%Y%m")  # the brand zone is UTC
        assert row["target_url"] == (
            "https://ex.com/a?utm_source=facebook&utm_medium=social"
            f"&utm_campaign=brand-{month}&utm_content={s.post_id}"
        )

    # AC 3: one code per (variant, URL)
    async def test_fr_i7_3_every_url_and_the_link_share_one_code_per_variant(
        self, committed: Committed, storage: Any, link_domain: Domain
    ) -> None:
        r, rec = recording_rig(committed, storage)
        s, _ = await claimed(r, platforms=("instagram", "facebook"), asset=False)
        ig, fb = s.variants["instagram"], s.variants["facebook"]
        fb_text = "See https://ex.com/a. And https://ex.com/a!"
        await set_variant(r.engine, fb, text=fb_text, link="https://ex.com/a")
        await set_variant(r.engine, ig, first_comment="More: https://ex.com/a", link=None)
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "published"
        [fb_row] = await short_links(r.engine, fb)
        [ig_row] = await short_links(r.engine, ig)
        assert fb_row["code"] != ig_row["code"]
        for row, platform, variant_id in ((fb_row, "facebook", fb), (ig_row, "instagram", ig)):
            assert re.fullmatch(short(), row["short_url"])
            assert row["short_url"] == f"{ORIGIN}/l/{row['code']}"
            assert row["url_hash"] == sha("https://ex.com/a")
            assert (row["platform"], row["post_variant_id"]) == (platform, variant_id)
            assert (row["post_id"], row["brand_id"]) == (s.post_id, s.brand_id)
            assert row["workspace_id"] == committed.workspace_id
        specs = {spec.platform: spec for _, spec in rec.sent}
        u = fb_row["short_url"]
        assert specs["facebook"].caption == compose("facebook", f"See {u}. And {u}!")
        assert specs["facebook"].link == u
        assert specs["instagram"].first_comment == f"More: {ig_row['short_url']}"
        assert specs["instagram"].caption == compose("instagram", s.texts["instagram"])
        assert specs["instagram"].link is None
        # The stored variants keep the original URLs.
        stored = await one(r.engine, "SELECT text, link FROM post_variants WHERE id = :i", i=fb)
        assert stored == {"text": fb_text, "link": "https://ex.com/a"}

    async def test_fr_i7_3_a_link_is_taken_whole(
        self, committed: Committed, storage: Any, link_domain: Domain
    ) -> None:
        r, rec = recording_rig(committed, storage)
        s, _ = await claimed(r, platforms=("facebook",), asset=False)
        fb = s.variants["facebook"]
        await set_variant(r.engine, fb, link="https://en.wikipedia.org/wiki/Foo_(bar)")
        await r.run_once()
        [row] = await short_links(r.engine, fb)
        assert row["url_hash"] == sha("https://en.wikipedia.org/wiki/Foo_(bar)")
        assert row["target_url"].startswith("https://en.wikipedia.org/wiki/Foo_(bar)?utm_source=")
        [(_, spec)] = rec.sent
        assert spec.link == row["short_url"]
        assert spec.caption == s.captions["facebook"]

    # AC 4: determinism
    async def test_fr_i7_4_resend_retry_and_export_send_the_same_content(
        self, committed: Committed, storage: Any, link_domain: Domain
    ) -> None:
        slow = publish_error("rate_limited", "Slow down.", True)
        r, rec = recording_rig(committed, storage, fail_before=[slow])
        s, _ = await claimed(r)  # instagram, with an image
        ig = s.variants["instagram"]
        await set_variant(
            r.engine,
            ig,
            text="Book at https://ex.com/book?x=1.",
            first_comment="More: https://ex.com/menu",
            link="https://ex.com/a",
        )
        await r.run_once()  # attempt 1: a retryable error, so a retry later
        assert len(await short_links(r.engine, ig)) == 3
        await make_due(r.engine, s.post_id)
        assert (await r.tick())["claimed"] == 1
        rec.fail_after.append(RuntimeError())
        await r.run_once()  # attempt 2: accepted, then the worker crashed (in doubt)
        assert len(await short_links(r.engine, ig)) == 3
        rec.fail_before.append(slow)
        await requeue_now(r.engine, (await post_row(r.engine, s.post_id))["publish_job_id"])
        await r.run_once()  # the re-send of key :2 is rate limited
        assert len(await short_links(r.engine, ig)) == 3
        r.route(instagram=export_publisher(storage))
        await requeue_now(r.engine, (await post_row(r.engine, s.post_id))["publish_job_id"])
        await r.run_once()  # the re-send of key :2 goes to the export
        assert (await post_row(r.engine, s.post_id))["status"] == "exported"
        assert len(await short_links(r.engine, ig)) == 3
        assert [key for key, _ in rec.sent] == [f"{ig}:1", f"{ig}:2", f"{ig}:2"]
        first = content(rec.sent[0][1])
        assert all(content(spec) == first for _, spec in rec.sent)
        caption, first_comment, link = first
        assert re.fullmatch(short("Book at ", ".\n\n#ramen #tonkotsu"), caption)
        assert first_comment is not None
        assert re.fullmatch(short("More: "), first_comment)
        assert link is not None
        assert re.fullmatch(short(), link)
        keys = mod("app.providers.storage.keys")
        data = await storage.get(keys.export_key(committed.workspace_id, s.brand_id, ig))
        zf = zipfile.ZipFile(io.BytesIO(data))
        assert zf.read("caption.txt") == caption.encode()
        settings = json.loads(zf.read("post.json"))
        assert (settings["first_comment"], settings["link"]) == (first_comment, link)

    async def test_fr_i7_4_a_domain_change_keeps_stored_links(
        self, committed: Committed, storage: Any, link_domain: Domain
    ) -> None:
        r, rec = recording_rig(committed, storage, fail_after=[RuntimeError()])
        s, job_id = await claimed(r)
        ig = s.variants["instagram"]
        await set_variant(r.engine, ig, text="Book https://ex.com/book", link=None)
        await r.run_once()  # in doubt
        link_domain("https://go.example.com")
        await requeue_now(r.engine, job_id)
        await r.run_once()  # the re-send
        assert (await post_row(r.engine, s.post_id))["status"] == "published"
        assert [key for key, _ in rec.sent] == [f"{ig}:1", f"{ig}:1"]
        assert content(rec.sent[0][1]) == content(rec.sent[1][1])
        [row] = await short_links(r.engine, ig)
        assert row["short_url"].startswith(f"{ORIGIN}/l/")
        assert rec.sent[1][1].caption == compose("instagram", f"Book {row['short_url']}")
        # A new post afterwards uses the new origin: the change took effect.
        later, _ = await claimed(r)
        await set_variant(r.engine, later.variants["instagram"], text="Book https://ex.com/book")
        await r.run_once()
        caption = rec.sent[-1][1].caption
        pattern = short("Book ", "\n\n#ramen #tonkotsu", origin="https://go.example.com")
        assert re.fullmatch(pattern, caption)

    async def test_fr_i7_4_a_resend_from_before_short_links_sends_the_original(
        self, committed: Committed, storage: Any, link_domain: Domain
    ) -> None:
        r, rec = recording_rig(committed, storage)
        s, job_id = await claimed(r, asset=False)
        ig = s.variants["instagram"]
        # 2200 characters as written, so over the limit once shortened: still never refused.
        original = {
            "text": NEAR_LIMIT,
            "first_comment": "More: https://ex.com/menu",
            "link": "https://ex.com/a",
        }
        await set_variant(r.engine, ig, **original)
        assert len(compose("instagram", NEAR_LIMIT)) == 2200
        attempt = mod("app.domain.publishing").PublishAttempt(
            workspace_id=committed.workspace_id,
            post_id=s.post_id,
            post_variant_id=ig,
            platform="instagram",
            attempt_no=1,
            round=1,
            status="publishing",
            job_id=job_id,
            idempotency_key=f"{ig}:1",
        )
        async with AsyncSession(r.engine) as session:
            session.add(attempt)
            await session.commit()
        await r.run_once()  # the in-doubt attempt was sent before this job existed
        assert [key for key, _ in rec.sent] == [f"{ig}:1"]
        assert content(rec.sent[0][1]) == (
            compose("instagram", NEAR_LIMIT),
            original["first_comment"],
            original["link"],
        )
        assert await short_links(r.engine, ig) == []
        assert (await post_row(r.engine, s.post_id))["status"] == "published"

    async def test_fr_i7_4_a_short_link_in_the_text_is_kept(
        self, committed: Committed, storage: Any, link_domain: Domain
    ) -> None:
        link_domain("https://go.example.com")
        r, rec = recording_rig(committed, storage)
        s, _ = await claimed(r, asset=False)
        ig = s.variants["instagram"]
        body = "Seen at http://localhost:5110/l/abcdefghijk today."
        await set_variant(r.engine, ig, text=body, link=None)
        await r.run_once()
        [(_, spec)] = rec.sent
        assert spec.caption == compose("instagram", body)
        assert await short_links(r.engine, ig) == []

    # AC 5: the rig's publishers receive the rewritten spec
    async def test_fr_i7_5_export_receives_the_rewritten_spec(
        self, committed: Committed, storage: Any, link_domain: Domain
    ) -> None:
        r = Rig(committed, storage).route(**{p: export_publisher(storage) for p in PLATFORMS})
        s, _ = await claimed(r, platforms=("facebook",))
        fb = s.variants["facebook"]
        await set_variant(r.engine, fb, text="Menu: https://ex.com/menu", link="https://ex.com/a")
        await r.run_once()
        assert (await post_row(r.engine, s.post_id))["status"] == "exported"
        by_url = {row["url_hash"]: row["short_url"] for row in await short_links(r.engine, fb)}
        menu, home = by_url[sha("https://ex.com/menu")], by_url[sha("https://ex.com/a")]
        keys = mod("app.providers.storage.keys")
        data = await storage.get(keys.export_key(committed.workspace_id, s.brand_id, fb))
        zf = zipfile.ZipFile(io.BytesIO(data))
        assert zf.read("caption.txt") == compose("facebook", f"Menu: {menu}").encode()
        assert json.loads(zf.read("post.json"))["link"] == home

    async def test_fr_i7_5_fake_publisher_receives_the_rewritten_spec(
        self, rig: Rig, link_domain: Domain
    ) -> None:
        s, _ = await claimed(rig, platforms=("gbp",), asset=False)
        gbp = s.variants["gbp"]
        await set_variant(rig.engine, gbp, text="Order https://ex.com/order")
        await rig.run_once()
        [(spec, _)] = rig.fake.published.values()
        by_url = {row["url_hash"]: row["short_url"] for row in await short_links(rig.engine, gbp)}
        assert spec.caption == compose("gbp", f"Order {by_url[sha('https://ex.com/order')]}")
        assert spec.link == by_url[sha(s.links["gbp"])]

    # AC 6: the publish backstop
    async def test_fr_i7_6_a_caption_over_the_limit_once_shortened_is_refused(
        self, committed: Committed, storage: Any, link_domain: Domain
    ) -> None:
        r, rec = recording_rig(committed, storage)
        s, _ = await claimed(r, asset=False)  # review_flags=[], visual_source="none"
        await set_variant(r.engine, s.variants["instagram"], text=NEAR_LIMIT)
        assert len(compose("instagram", NEAR_LIMIT)) == 2200  # fits as written
        await r.run_once()
        message = "The Instagram caption is over 2200 characters once its links are shortened."
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["error_code"]) == ("failed", "validation_failed")
        assert attempt["error_message"] == message
        post = await post_row(r.engine, s.post_id)
        assert (post["status"], post["failure_reason"]) == ("failed", message)
        assert rec.sent == []


class TestFR_I7Round2:
    async def test_fr_i7_3_text_around_a_url_is_kept_and_targets_are_whole(
        self, committed: Committed, storage: Any, link_domain: Domain
    ) -> None:
        r, rec = recording_rig(committed, storage)
        s, _ = await claimed(r, platforms=("facebook",), asset=False)
        fb = s.variants["facebook"]
        lines = [
            ("メニューはこちら", "https://ex.com/menu", "。ご予約を"),
            ("Read ", "https://en.wikipedia.org/wiki/Foo_(bar)", " today"),
            ("(see ", "https://ex.com/a", ")."),
            ("Go ", "https://a.co/it's-here", " now"),
            ("Book ", "https://ex.com/book", "—it's quick"),
        ]
        body = "\n".join("".join(parts) for parts in lines)
        await set_variant(r.engine, fb, text=body + "\nhttps://straße.de/x", link=None)
        await r.run_once()
        found = {row["url_hash"]: row for row in await short_links(r.engine, fb)}
        assert len(found) == len(lines)  # straße.de is left as written
        for _, url, _ in lines:
            assert found[sha(url)]["target_url"].startswith(url + "?utm_source=facebook&"), url
        shortened = "\n".join(f"{a}{found[sha(url)]['short_url']}{b}" for a, url, b in lines)
        [(_, spec)] = rec.sent
        assert spec.caption == compose("facebook", shortened + "\nhttps://straße.de/x")

    async def test_fr_i7_6_a_refused_variant_keeps_no_short_links(
        self, committed: Committed, storage: Any, link_domain: Domain
    ) -> None:
        r, rec = recording_rig(committed, storage)
        s, _ = await claimed(r, asset=False)
        ig = s.variants["instagram"]
        await set_variant(r.engine, ig, text=NEAR_LIMIT, first_comment="More: https://ex.com/menu")
        await r.run_once()
        [attempt] = await attempts_of(r.engine, s.post_id)
        assert (attempt["status"], attempt["error_code"]) == ("failed", "validation_failed")
        assert rec.sent == []
        assert await short_links(r.engine, ig) == []  # never sent, so nothing is tracked
