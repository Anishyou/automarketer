"""Retention (NFR-S8): the batched purge, the daily marker and the worker tick that runs it.
Every test runs on a fresh scratch database, so counts are exact and no real data is touched."""

import asyncio
import importlib
import io
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from structlog.testing import capture_logs

from app.core.security import secret_box
from app.core.settings import Settings
from app.providers.aggregator import build_aggregator
from tests.helpers import accounts

COUNT_KEYS = {"crawl_pages", "jobs", "assets", "rate_limits", "audit_events"}
DAILY_KEYS = {
    "purged_crawl_pages",
    "purged_jobs",
    "purged_assets",
    "purged_rate_limits",
    "purged_audit_events",
}


def retention() -> Any:
    return importlib.import_module("app.services.retention")


def storage_cls() -> Any:
    return importlib.import_module("app.providers.storage.local").LocalDiskStorage


def png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, "PNG")
    return buf.getvalue()


@dataclass
class World:
    engine: AsyncEngine
    ws: uuid.UUID
    brand: uuid.UUID
    storage: Any


async def world(engine: AsyncEngine, tmp_path: Path, storage: Any = None) -> World:
    async with AsyncSession(engine, expire_on_commit=False) as s:
        ws = accounts().Workspace(name="Retention Kitchen")
        s.add(ws)
        await s.flush()
        brand = importlib.import_module("app.domain.brands").Brand(
            workspace_id=ws.id, website_url="https://example.com/"
        )
        s.add(brand)
        await s.commit()
    return World(engine, ws.id, brand.id, storage or storage_cls()(tmp_path / "bytes"))


async def sql(engine: AsyncEngine, statement: str, **params: Any) -> None:
    async with engine.begin() as conn:
        await conn.execute(text(statement), params)


async def one(engine: AsyncEngine, statement: str, **params: Any) -> Any:
    async with engine.connect() as conn:
        return (await conn.execute(text(statement), params)).scalar_one()


async def jobs(w: World, status: str, days: int, n: int = 1) -> list[uuid.UUID]:
    """`n` jobs in `status` whose updated_at is `days` ago."""
    async with w.engine.begin() as conn:
        found = await conn.execute(
            text(
                "INSERT INTO jobs (id, workspace_id, type, status, updated_at)"
                " SELECT gen_random_uuid(), :w, 'noop', :s, now() - make_interval(days => :d)"
                " FROM generate_series(1, :n) RETURNING id"
            ),
            {"w": w.ws, "s": status, "d": days, "n": n},
        )
        return [r[0] for r in found]


async def asset(
    w: World, parent: uuid.UUID | None = None, deleted_days: int | None = None
) -> tuple[uuid.UUID, str]:
    """An asset row with bytes in storage; deleted `deleted_days` ago, or live."""
    assets = importlib.import_module("app.domain.assets")
    keys = importlib.import_module("app.providers.storage.keys")
    row = assets.Asset(
        workspace_id=w.ws,
        brand_id=w.brand,
        parent_id=parent,
        variant="original" if parent is None else "1:1",
        type="image",
        source="uploaded",
        name="a",
        ext="png",
        size_bytes=1,
        width=8,
        height=8,
    )
    async with AsyncSession(w.engine, expire_on_commit=False) as s:
        s.add(row)
        await s.commit()
    if deleted_days is not None:
        await sql(
            w.engine,
            "UPDATE assets SET deleted_at = now() - make_interval(days => :d) WHERE id = :i",
            d=deleted_days,
            i=row.id,
        )
    key = keys.asset_key(w.ws, w.brand, row.id, "png")
    await w.storage.put(key, png())
    return uuid.UUID(str(row.id)), key


async def exists(w: World, key: str) -> bool:
    try:
        await w.storage.get(key)
    except Exception:
        return False
    return True


async def asset_ids(w: World) -> set[uuid.UUID]:
    async with w.engine.connect() as conn:
        return {r[0] for r in await conn.execute(text("SELECT id FROM assets"))}


async def purge(w: World, **kw: Any) -> tuple[dict[str, int], bool]:
    out: tuple[dict[str, int], bool] = await retention().purge(w.engine, w.storage, **kw)
    return out


class TestNFR_S8:
    async def test_nfr_s8_13_only_finished_jobs_older_than_30_days_go(
        self, scratch_engine: AsyncEngine, tmp_path: Path
    ) -> None:
        w = await world(scratch_engine, tmp_path)
        (succeeded,) = await jobs(w, "succeeded", 31)
        (dead,) = await jobs(w, "dead", 31)
        (cancelled,) = await jobs(w, "cancelled", 31)
        (queued,) = await jobs(w, "queued", 31)
        (running,) = await jobs(w, "running", 31)
        (recent,) = await jobs(w, "succeeded", 29)
        async with AsyncSession(scratch_engine) as s:
            s.add(
                importlib.import_module("app.domain.usage").UsageRecord(
                    workspace_id=w.ws,
                    job_id=succeeded,
                    provider="fake",
                    model="fake",
                    input_tokens=1,
                    output_tokens=1,
                    cost_usd=0,
                    duration_ms=1,
                )
            )
            slot = importlib.import_module("app.domain.calendar").CalendarSlot(
                workspace_id=w.ws,
                brand_id=w.brand,
                platform="instagram",
                starts_at=datetime.now(UTC) + timedelta(days=3),
                pillar="Menu hero",
                format="image",
                idea="Tonkotsu",
                why_now="Cold week",
                cites_kind="season",
                cites_label="winter",
            )
            s.add(slot)
            await s.flush()
            s.add(
                importlib.import_module("app.domain.posts").Post(
                    workspace_id=w.ws,
                    brand_id=w.brand,
                    slot_id=slot.id,
                    status="rejected",
                    pending_job_id=dead,
                )
            )
            await s.commit()

        with capture_logs() as logs:
            counts, done = await purge(w)

        assert counts == dict.fromkeys(COUNT_KEYS, 0) | {"jobs": 3}
        assert done is True
        assert await jobs_left(w) == {queued, running, recent}
        assert await one(scratch_engine, "SELECT count(*) FROM usage_records") == 1
        assert await one(scratch_engine, "SELECT job_id FROM usage_records") is None
        assert await one(scratch_engine, "SELECT pending_job_id FROM posts") is None
        assert {succeeded, dead, cancelled}.isdisjoint(await jobs_left(w))
        (event,) = [e for e in logs if e["event"] == "retention_purged"]
        assert {k: event[k] for k in COUNT_KEYS} == counts

    async def test_nfr_s8_14_expired_assets_go_with_their_children_and_bytes(
        self, scratch_engine: AsyncEngine, tmp_path: Path
    ) -> None:
        w = await world(scratch_engine, tmp_path)
        gone_original, gone_key = await asset(w, deleted_days=31)
        child_a, key_a = await asset(w, gone_original, 31)
        child_b, key_b = await asset(w, gone_original)  # a live child still goes first
        recent, recent_key = await asset(w, deleted_days=29)
        recent_child, recent_child_key = await asset(w, recent, 29)
        live, live_key = await asset(w)
        under_live, under_live_key = await asset(w, live, 31)

        counts, done = await purge(w)

        assert done is True
        assert counts["assets"] == 4
        assert await asset_ids(w) == {recent, recent_child, live}
        for key in (gone_key, key_a, key_b, under_live_key):
            assert not await exists(w, key)
        for key in (recent_key, recent_child_key, live_key):
            assert await exists(w, key)
        assert {gone_original, child_a, child_b, under_live}.isdisjoint(await asset_ids(w))

    async def test_nfr_s8_14_a_variant_of_a_purged_asset_is_blocked_for_review(
        self, scratch_engine: AsyncEngine, tmp_path: Path
    ) -> None:
        w = await world(scratch_engine, tmp_path)
        original, _ = await asset(w, deleted_days=31)
        posts = importlib.import_module("app.domain.posts")
        async with AsyncSession(scratch_engine, expire_on_commit=False) as s:
            slot = importlib.import_module("app.domain.calendar").CalendarSlot(
                workspace_id=w.ws,
                brand_id=w.brand,
                platform="instagram",
                starts_at=datetime.now(UTC) + timedelta(days=3),
                pillar="Menu hero",
                format="image",
                idea="Tonkotsu",
                why_now="Cold week",
                cites_kind="season",
                cites_label="winter",
            )
            s.add(slot)
            await s.flush()
            post = posts.Post(
                workspace_id=w.ws, brand_id=w.brand, slot_id=slot.id, status="needs_review"
            )
            s.add(post)
            await s.flush()
            s.add(
                posts.PostVariant(
                    workspace_id=w.ws,
                    post_id=post.id,
                    platform="instagram",
                    text="t",
                    hashtags=[],
                    alt_text="a",
                    language="en",
                    visual_source="uploaded",
                    asset_id=original,
                    ai_generated=False,
                    visual_reason="Real photo.",
                    review_flags=[],
                )
            )
            await s.commit()

        counts, _ = await purge(w)

        assert counts["assets"] == 1
        assert await one(scratch_engine, "SELECT asset_id FROM post_variants") is None
        async with AsyncSession(scratch_engine) as s:
            loaded = (await s.scalars(select(posts.Post).where(posts.Post.id == post.id))).one()
            blocks = await importlib.import_module("app.services.review")._blocks(s, loaded)
        assert blocks == ["block:no_visual"]

    async def test_nfr_s8_14_a_failing_key_keeps_its_family_and_not_the_others(
        self, scratch_engine: AsyncEngine, tmp_path: Path
    ) -> None:
        bad: set[str] = set()

        class Flaky(storage_cls()):  # type: ignore[misc]
            async def delete(self, key: str) -> None:
                if key in bad:
                    raise OSError("disk says no")
                await super().delete(key)

        w = await world(scratch_engine, tmp_path, Flaky(tmp_path / "bytes"))
        kept, _ = await asset(w, deleted_days=31)
        kept_child, bad_key = await asset(w, kept, 31)
        sibling, sibling_key = await asset(w, kept, 31)
        other, other_key = await asset(w, deleted_days=31)
        other_child, other_child_key = await asset(w, other, 31)
        bad.add(bad_key)

        with capture_logs() as logs:
            counts, _ = await purge(w)

        assert {kept, kept_child} <= await asset_ids(w)  # the family's original stays too
        assert {other, other_child}.isdisjoint(await asset_ids(w))
        assert not await exists(w, other_key)
        assert not await exists(w, other_child_key)
        assert counts["assets"] == 3  # the sibling, other and other_child
        assert sibling not in await asset_ids(w)  # its bytes went, so its row goes too
        assert not await exists(w, sibling_key)
        failed = [e for e in logs if e["event"] == "retention_asset_failed"]
        assert [str(e["asset_id"]) for e in failed] == [str(kept_child)]
        assert "OSError" in repr(failed[0])
        assert bad_key not in repr(logs)
        assert "disk says no" not in repr(logs)

        bad.clear()  # the next run retries the kept rows
        counts, done = await purge(w)
        assert done is True
        assert await asset_ids(w) == set()

    async def test_nfr_s8_15_crawl_pages_and_rate_limits_older_than_their_window_go(
        self, scratch_engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        w = await world(scratch_engine, tmp_path)
        (job,) = await jobs(w, "running", 0)  # young, so the page rows are not cascaded away
        for position, days in enumerate((31, 29)):
            await sql(
                scratch_engine,
                "INSERT INTO crawl_pages (id, workspace_id, brand_id, job_id, position, url,"
                " status_code, content_type, content, created_at)"
                " VALUES (gen_random_uuid(), :w, :b, :j, :p, 'https://example.com/', 200,"
                " 'text/html', convert_to('x', 'UTF8'), now() - make_interval(days => :d))",
                w=w.ws,
                b=w.brand,
                j=job,
                p=position,
                d=days,
            )
        for key, days in (("old", 8), ("fresh", 6)):
            await sql(
                scratch_engine,
                "INSERT INTO rate_limits (id, key, window_start, count)"
                " VALUES (gen_random_uuid(), :k, now() - make_interval(days => :d), 1)",
                k=key,
                d=days,
            )
        crawl = importlib.import_module("app.services.brand_intake.crawl")
        original = crawl.purge_expired_pages
        calls: list[int] = []

        async def spy(db: AsyncSession) -> int:
            calls.append(1)
            out: int = await original(db)
            return out

        monkeypatch.setattr(crawl, "purge_expired_pages", spy)

        counts, _ = await purge(w)

        assert calls == [1]
        assert counts["crawl_pages"] == 1
        assert counts["rate_limits"] == 1
        assert await one(scratch_engine, "SELECT count(*) FROM crawl_pages") == 1
        assert await one(scratch_engine, "SELECT position FROM crawl_pages") == 1  # the 29-day row
        assert await one(scratch_engine, "SELECT key FROM rate_limits") == "fresh"

    async def test_nfr_s8_16_batches_of_500_and_a_second_run_finds_nothing(
        self, scratch_engine: AsyncEngine, tmp_path: Path
    ) -> None:
        w = await world(scratch_engine, tmp_path)
        await jobs(w, "succeeded", 31, 1201)
        counts, done = await purge(w, max_batches=1)
        assert counts["jobs"] == 500
        assert done is False

        counts, done = await purge(w)
        assert counts["jobs"] == 701
        assert done is True

        with capture_logs() as logs:
            counts, done = await purge(w)
        assert counts == dict.fromkeys(COUNT_KEYS, 0)
        assert done is True
        assert [e for e in logs if e["event"] == "retention_purged"] == []

    async def test_nfr_s8_16_one_purge_takes_all_1201_jobs(
        self, scratch_engine: AsyncEngine, tmp_path: Path
    ) -> None:
        w = await world(scratch_engine, tmp_path)
        await jobs(w, "succeeded", 31, 1201)
        counts, done = await purge(w)
        assert counts["jobs"] == 1201
        assert done is True
        assert await jobs_left(w) == set()

    async def test_nfr_s8_16_concurrent_job_purges_split_the_rows(
        self, scratch_engine: AsyncEngine, tmp_path: Path
    ) -> None:
        w = await world(scratch_engine, tmp_path)
        await jobs(w, "succeeded", 31, 1201)
        (a, _), (b, _) = await asyncio.gather(purge(w), purge(w))
        assert a["jobs"] + b["jobs"] == 1201
        assert await jobs_left(w) == set()

    async def test_nfr_s8_16_concurrent_asset_purges_leave_no_orphans(
        self, scratch_engine: AsyncEngine, tmp_path: Path
    ) -> None:
        w = await world(scratch_engine, tmp_path)
        for _ in range(30):
            original, _ = await asset(w, deleted_days=31)
            await asset(w, original, 31)
            await asset(w, original, 31)
        (a, _), (b, _) = await asyncio.gather(purge(w), purge(w))
        assert a["assets"] + b["assets"] == 90
        assert await asset_ids(w) == set()
        orphans = await one(
            scratch_engine,
            "SELECT count(*) FROM assets c WHERE c.parent_id IS NOT NULL"
            " AND NOT EXISTS (SELECT 1 FROM assets p WHERE p.id = c.parent_id)",
        )
        assert orphans == 0


async def jobs_left(w: World) -> set[uuid.UUID]:
    async with w.engine.connect() as conn:
        return {r[0] for r in await conn.execute(text("SELECT id FROM jobs"))}


class TestNFR_S8_Daily:
    async def test_nfr_s8_17_run_daily_purges_once_a_day(
        self, scratch_engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        w = await world(scratch_engine, tmp_path)
        await jobs(w, "succeeded", 31, 2)
        real = retention().purge
        calls: list[int] = []

        async def spy(*args: Any, **kw: Any) -> Any:
            calls.append(1)
            return await real(*args, **kw)

        monkeypatch.setattr(retention(), "purge", spy)

        first = await retention().run_daily(scratch_engine, w.storage)
        assert set(first) == DAILY_KEYS
        assert first["purged_jobs"] == 2
        assert calls == [1]
        assert await retention().run_daily(scratch_engine, w.storage) == {}
        assert calls == [1]

        await sql(
            scratch_engine,
            "UPDATE rate_limits SET window_start = window_start - interval '1 day'"
            " WHERE key = 'retention:daily'",
        )
        again = await retention().run_daily(scratch_engine, w.storage)
        assert set(again) == DAILY_KEYS
        assert calls == [1, 1]

    async def test_nfr_s8_17_an_unfinished_purge_sets_no_marker_and_resumes(
        self, scratch_engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        w = await world(scratch_engine, tmp_path)
        calls: list[int] = []

        async def partial(*args: Any, **kw: Any) -> tuple[dict[str, int], bool]:
            calls.append(1)
            return dict.fromkeys(COUNT_KEYS, 0), False

        monkeypatch.setattr(retention(), "purge", partial)

        for expected in (1, 2):
            out = await retention().run_daily(scratch_engine, w.storage)
            assert set(out) == DAILY_KEYS
            assert len(calls) == expected
        assert (
            await one(
                scratch_engine, "SELECT count(*) FROM rate_limits WHERE key = 'retention:daily'"
            )
            == 0
        )


async def bulk_assets(
    w: World, n: int, deleted_days: int, parent: uuid.UUID | None = None
) -> list[uuid.UUID]:
    """`n` asset rows without bytes, deleted (and last updated) `deleted_days` ago, under
    `parent` if given."""
    async with w.engine.begin() as conn:
        found = await conn.execute(
            text(
                "INSERT INTO assets (id, workspace_id, brand_id, parent_id, variant, type, source,"
                " name, ext, size_bytes, deleted_at, updated_at)"
                " SELECT gen_random_uuid(), :w, :b, CAST(:p AS uuid),"
                " CASE WHEN :p IS NULL THEN 'original' ELSE '1:1' END, 'image', 'uploaded', 'a',"
                " 'png', 1, now() - make_interval(days => :d), now() - make_interval(days => :d)"
                " FROM generate_series(1, :n) RETURNING id"
            ),
            {"w": w.ws, "b": w.brand, "p": parent, "d": deleted_days, "n": n},
        )
        return [r[0] for r in found]


async def marker(engine: AsyncEngine) -> int:
    n: int = await one(engine, "SELECT count(*) FROM rate_limits WHERE key = 'retention:daily'")
    return n


class TestNFR_S8_Progress:
    async def test_nfr_s8_14_rows_that_keep_failing_are_tried_once_and_the_day_finishes(
        self, scratch_engine: AsyncEngine, tmp_path: Path
    ) -> None:
        keys = importlib.import_module("app.providers.storage.keys")
        bad: set[str] = set()

        class Denied(storage_cls()):  # type: ignore[misc]
            async def delete(self, key: str) -> None:
                if key in bad:
                    raise PermissionError("denied")
                await super().delete(key)

        w = await world(scratch_engine, tmp_path, Denied(tmp_path / "bytes"))
        live, _ = await asset(w)
        failing = await bulk_assets(w, 120, 31) + await bulk_assets(w, 120, 31, live)
        bad |= {keys.asset_key(w.ws, w.brand, i, "png") for i in failing}
        good = await bulk_assets(w, 5, 31)

        with capture_logs() as logs:
            out = await retention().run_daily(scratch_engine, w.storage)

        assert out["purged_assets"] == 5
        assert await marker(scratch_engine) == 1  # the day finished despite 240 failing rows
        left = await asset_ids(w)
        assert set(good).isdisjoint(left)
        assert set(failing) <= left
        failed = [e["asset_id"] for e in logs if e["event"] == "retention_asset_failed"]
        assert sorted(failed) == sorted(str(i) for i in failing)  # once per row per pass

        # The next UTC day retries them, and now they go.
        bad.clear()
        await sql(
            scratch_engine,
            "UPDATE rate_limits SET window_start = window_start - interval '1 day'"
            " WHERE key = 'retention:daily'",
        )
        await sql(scratch_engine, "UPDATE assets SET updated_at = updated_at - interval '1 day'")
        again = await retention().run_daily(scratch_engine, w.storage)
        assert again["purged_assets"] == 240
        assert await asset_ids(w) == {live}

    async def test_nfr_s8_18_a_tick_spends_at_most_its_budget_on_retention(
        self, scratch_engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class Slow(storage_cls()):  # type: ignore[misc]
            async def delete(self, key: str) -> None:
                await asyncio.sleep(0.2)
                await super().delete(key)

        w = await world(scratch_engine, tmp_path, Slow(tmp_path / "bytes"))
        await bulk_assets(w, 30, 31)
        assert retention().TICK_BUDGET <= 5
        monkeypatch.setattr(retention(), "TICK_BUDGET", 1.0)

        started = time.monotonic()
        first = await retention().run_daily(scratch_engine, w.storage)
        elapsed = time.monotonic() - started

        assert elapsed < 1.0 + 0.2 + 1.0  # the budget, one storage call and some slack
        assert 0 < first["purged_assets"] < 30
        assert await marker(scratch_engine) == 0  # not done, so the next tick carries on
        total = first["purged_assets"]
        for _ in range(10):
            if await marker(scratch_engine):
                break
            total += (await retention().run_daily(scratch_engine, w.storage))["purged_assets"]
        assert total == 30
        assert await marker(scratch_engine) == 1


def tick_kwargs(storage: Any) -> dict[str, Any]:
    settings = Settings(_env_file=None)
    publishers = importlib.import_module("app.providers.publishers")
    return {
        "publishers": publishers.build_publishers(settings, storage),
        "storage": storage,
        "aggregator": build_aggregator(settings),
        "box": secret_box(settings),
    }


class TestNFR_S8_Tick:
    async def test_nfr_s8_18_tick_returns_the_scheduler_and_purge_counts(
        self, scratch_engine: AsyncEngine, tmp_path: Path
    ) -> None:
        w = await world(scratch_engine, tmp_path)
        await jobs(w, "succeeded", 31, 3)
        worker = importlib.import_module("app.worker")
        out = await worker.tick(scratch_engine, **tick_kwargs(w.storage))
        # A superset: later jobs add steps to scheduler.tick (031 adds "digests").
        assert set(out) >= {"scheduled", "reconciled", "claimed"} | DAILY_KEYS
        assert out["purged_jobs"] == 3

    async def test_nfr_s8_18_a_retention_error_is_logged_and_not_raised(
        self, scratch_engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        w = await world(scratch_engine, tmp_path)

        async def boom(*args: Any, **kw: Any) -> Any:
            raise RuntimeError("secret detail")

        monkeypatch.setattr(retention(), "run_daily", boom)
        worker = importlib.import_module("app.worker")
        with capture_logs() as logs:
            out = await worker.tick(scratch_engine, **tick_kwargs(w.storage))
        assert set(out) >= {"scheduled", "reconciled", "claimed"}
        assert DAILY_KEYS.isdisjoint(out)
        (failed,) = [e for e in logs if e["event"] == "retention_failed"]
        assert "RuntimeError" in repr(failed)
        assert "secret detail" not in repr(logs)

    async def test_nfr_s8_18_a_scheduler_error_still_runs_retention_and_is_raised(
        self, scratch_engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        w = await world(scratch_engine, tmp_path)
        calls: list[int] = []

        async def scheduler_boom(*args: Any, **kw: Any) -> Any:
            raise ValueError("scheduler")

        async def retention_boom(*args: Any, **kw: Any) -> Any:
            calls.append(1)
            raise RuntimeError("retention")

        monkeypatch.setattr(
            importlib.import_module("app.workers.scheduler"), "tick", scheduler_boom
        )
        monkeypatch.setattr(retention(), "run_daily", retention_boom)
        worker = importlib.import_module("app.worker")
        with pytest.raises(ValueError, match="scheduler"):
            await worker.tick(scratch_engine, **tick_kwargs(w.storage))
        assert calls == [1]
