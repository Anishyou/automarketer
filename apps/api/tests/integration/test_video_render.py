"""Slideshow video posts (FR-E2, FR-F1, FR-F2, FR-F8, FR-L3): the video plan in post generation, the
`generating` wait, the `video_render` job (charge, progress, cancel, fallback), its store and
attach, retry recovery and the docs. Names follow the acceptance criteria of job 046; the
MEDIA_RULES unit tests, the publishing test, the digest and landing test, and the provider unit
tests sit next to the code they extend (test_aggregator, test_aggregator_publishing, test_digest,
test_video_spec)."""

import importlib
import io
import json
import re
import shutil
import subprocess
import tempfile
import uuid
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.testing import capture_logs

from app.providers.moderation.base import ModerationResult
from app.providers.moderation.fake import FakeModerationProvider
from app.providers.storage.base import Storage
from app.providers.text.base import ProviderError
from app.providers.video.base import FPS, SIZES, RenderedVideo, SlideshowSpec, VideoProvider
from app.providers.video.ffmpeg import FfmpegSlideshowProvider
from tests.conftest import Committed
from tests.helpers import as_, job_row, link_brand, make_worker, sql
from tests.integration import test_post_generation
from tests.integration.test_brand_profile import profile, seed
from tests.integration.test_brand_safety_gate import Net
from tests.integration.test_calendar import Env, rows, scalar
from tests.integration.test_post_generation import (
    Rig,
    add_asset,
    add_slot,
    canned_copy,
    flag_keys,
    png,
    post_slot,
)
from tests.integration.test_webhooks import add_hook, announced

env = test_post_generation.env  # the fixture by name: pytest collects it from this module

REPO_ROOT = Path(__file__).resolve().parents[4]
CLAUDE_MD = REPO_ROOT / "CLAUDE.md"
RUNBOOK_MD = REPO_ROOT / "docs" / "RUNBOOK.md"
FONT_PATHS = ["C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
needs_ffprobe = pytest.mark.skipif(shutil.which("ffprobe") is None, reason="ffprobe not installed")

# The spec's verbatim sentences.
VIDEO_PLANNED = (
    " A slideshow video of real photos is being made; this photo shows until it is ready."
)
ONE_IMAGE_FEW_PHOTOS = " It is planned as one image, because a video needs at least 3 real photos."
ONE_IMAGE_NO_REAL = " It is planned as one image, because videos are made only from real photos."
ONE_IMAGE_CAROUSEL = " It is planned as one image, because carousels come later."
RENDERED = "Slideshow video of {n} real photos."
FALLBACK = {
    "too_few_photos": (
        "Planned as a video, but fewer than 3 photos could be used, so it is one photo."
    ),
    "moderation_unavailable": (
        "Planned as a video, but the photos couldn't be checked, so it is one photo."
    ),
    "quota_exceeded": "Planned as a video, but today's video limit is reached, so it is one photo.",
    "cancelled": "Planned as a video, but the video was cancelled, so it is one photo.",
    "render_failed": "Planned as a video, but the video couldn't be made, so it is one photo.",
    "output_invalid": "Planned as a video, but the video couldn't be made, so it is one photo.",
}
MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"slideshow-payload"
COLOURS = ["red", "green", "blue", "yellow", "purple", "orange", "pink", "brown", "cyan", "gray"]
STALE = {"level": "warn", "code": "stale_flag", "message": "A note.", "match": None}


def pg() -> Any:
    return importlib.import_module("app.services.post_generation")


def mod(name: str) -> Any:
    return importlib.import_module(name)


# ---------------------------------------------------------------- test doubles


class FlakyStorage(Storage):
    """Local storage whose `put` of an .mp4 raises while `fail_puts` is not 0 (-1: forever)."""

    def __init__(self, inner: Storage) -> None:
        self.inner = inner
        self.fail_puts = 0

    async def put(self, key: str, data: bytes) -> None:
        if key.endswith(".mp4") and self.fail_puts != 0:
            if self.fail_puts > 0:
                self.fail_puts -= 1
            raise OSError("disk full")
        await self.inner.put(key, data)

    async def get(self, key: str) -> bytes:
        return await self.inner.get(key)

    async def delete(self, key: str) -> None:
        await self.inner.delete(key)

    async def signed_url(self, key: str, expires_in: int = 900) -> str:
        return await self.inner.signed_url(key, expires_in)

    async def check(self) -> None:
        await self.inner.check()


Hook = Callable[[SlideshowSpec, Any], Awaitable[RenderedVideo | None]]


class RecordingVideo(VideoProvider):
    """Records every spec; `hook` may act inside render (and return a result of its own)."""

    def __init__(self) -> None:
        self.specs: list[SlideshowSpec] = []
        self.hook: Hook | None = None
        self.inner: VideoProvider | None = None

    async def render(self, spec: SlideshowSpec, control: Any) -> RenderedVideo:
        self.specs.append(spec)
        if self.hook is not None and (out := await self.hook(spec, control)) is not None:
            return out
        if self.inner is not None:
            return await self.inner.render(spec, control)
        width, height = SIZES[spec.aspect]
        return RenderedVideo(MP4, width, height, spec.expected_duration_s, FPS, "h264")


class FlaggingModeration(FakeModerationProvider):
    """Flags an image whose bytes are in `flag`; records every call."""

    def __init__(self) -> None:
        super().__init__()
        self.flag: set[bytes] = set()

    async def moderate(
        self, *, text: str | None = None, image: bytes | None = None
    ) -> ModerationResult:
        out = await super().moderate(text=text, image=image)
        if image is not None and image in self.flag:
            return ModerationResult(True, ["violence"])
        return out


class VRig(Rig):
    """The post-generation rig with a flaky storage, a recording video provider and a flagging
    moderation provider."""

    def __init__(self, c: Committed, tmp_path: Path, *script: str) -> None:
        super().__init__(c, tmp_path, *script)
        self.root = tmp_path
        self.inner = self.storage
        self.storage = FlakyStorage(self.inner)
        self.video = RecordingVideo()
        self.mod = FlaggingModeration()
        self.registry.moderation = self.mod

    def handlers(self, http: Any) -> dict[str, Any]:
        kw = {"registry": self.registry, "storage": self.storage, "client": http}

        def lazy(name: str, **extra: Any) -> Any:
            # Imported when the job runs, so the other jobs work before video_render exists.
            async def run(ctx: Any, payload: dict[str, Any]) -> Any:
                handler = mod(f"app.workers.handlers.{name}").run
                return await partial(handler, **kw, **extra)(ctx, payload)

            return run

        return {
            "post_generation": lazy("post_generation"),
            "post_regeneration": lazy("post_regeneration"),
            "video_render": lazy("video_render", video=self.video),
        }


@pytest.fixture
def vr(committed: Committed, tmp_path: Path) -> VRig:
    return VRig(committed, tmp_path)


@pytest.fixture
def cap_one(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    get_settings = mod("app.core.settings").get_settings
    monkeypatch.setenv("CAP_RENDERS_PER_DAY", "1")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


# ---------------------------------------------------------------- helpers


async def ready(env: Env, **changes: Any) -> None:
    await seed(env.c, env.brand_id, profile(**changes))
    await env.save_strategy()


async def photos(
    env: Env, vr: VRig, n: int, source: str = "owner"
) -> list[tuple[uuid.UUID, bytes]]:
    """n image assets, created in order (so the last one is the newest)."""
    return [await add_asset(env, vr, COLOURS[i], source=source) for i in range(n)]


async def add_raw(
    env: Env,
    vr: VRig,
    data: bytes,
    *,
    type: str,  # noqa: A002
    ext: str,
    name: str = "a",
    source: str = "uploaded",
    width: int | None = 16,
    height: int | None = 16,
    deleted: bool = False,
    created_by: uuid.UUID | None = None,
    store: bool = True,
    **extra: Any,
) -> uuid.UUID:
    """An original asset of any type, with its bytes stored."""
    assets = mod("app.domain.assets")
    keys = mod("app.providers.storage.keys")
    asset = assets.Asset(
        workspace_id=env.c.workspace_id,
        brand_id=env.brand_id,
        variant="original",
        type=type,
        source=source,
        name=name,
        ext=ext,
        size_bytes=len(data),
        width=width,
        height=height,
        deleted_at=datetime.now(UTC) if deleted else None,
        created_by=created_by,
        **extra,
    )
    async with AsyncSession(env.c.engine, expire_on_commit=False) as s:
        s.add(asset)
        await s.commit()
    if store:
        key = keys.asset_key(env.c.workspace_id, env.brand_id, asset.id, ext)
        await vr.inner.put(key, data)
    return uuid.UUID(str(asset.id))


def key_of(env: Env, asset_id: uuid.UUID, ext: str = "png") -> str:
    key: str = mod("app.providers.storage.keys").asset_key(
        env.c.workspace_id, env.brand_id, asset_id, ext
    )
    return key


async def run_type(env: Env, vr: VRig, job_type: str, net: Net | None = None) -> None:
    """Runs one job of `job_type`; every other queued job is parked first (lessons, 013)."""
    await sql(
        env.c.engine,
        "UPDATE jobs SET status = 'succeeded' WHERE type <> :t AND status = 'queued'",
        t=job_type,
    )
    await sql(
        env.c.engine,
        "UPDATE jobs SET run_after = now() - interval '1 second' "
        "WHERE type = :t AND status = 'queued'",
        t=job_type,
    )
    async with (net or Net()).client() as http:
        worker = make_worker(env.c.engine, handlers=vr.handlers(http))
        assert await worker.run_once() is True, f"no {job_type} job was waiting"


async def write(
    env: Env, vr: VRig, platform: str = "instagram", fmt: str = "video", days: int = 3
) -> uuid.UUID:
    """A slot and the post_generation job for it, run; returns the post id."""
    slot = await add_slot(env, platform, fmt, days=days)
    r = await post_slot(env, slot)
    assert r.status_code == 202, r.text
    await run_type(env, vr, "post_generation")
    post = await scalar(env.c.engine, "SELECT id FROM posts WHERE slot_id = :s", s=slot)
    return uuid.UUID(str(post))


async def jobs_of(env: Env, job_type: str) -> list[dict[str, Any]]:
    return await rows(env.c.engine, "SELECT * FROM jobs WHERE type = :t ORDER BY id", t=job_type)


async def render(env: Env, vr: VRig, net: Net | None = None) -> dict[str, Any]:
    """Runs the oldest queued video_render job once; returns its row."""
    queued = [j for j in await jobs_of(env, "video_render") if j["status"] == "queued"]
    await run_type(env, vr, "video_render", net)
    return await job_row(env.c.engine, queued[0]["id"])


async def post_of(env: Env, post_id: uuid.UUID) -> dict[str, Any]:
    (row,) = await rows(env.c.engine, "SELECT * FROM posts WHERE id = :i", i=post_id)
    return row


async def variant_of(env: Env, post_id: uuid.UUID) -> dict[str, Any]:
    (row,) = await rows(env.c.engine, "SELECT * FROM post_variants WHERE post_id = :i", i=post_id)
    return row


async def events_of(env: Env, post_id: uuid.UUID) -> list[dict[str, Any]]:
    return await rows(
        env.c.engine, "SELECT * FROM review_events WHERE post_id = :i ORDER BY id", i=post_id
    )


async def videos(env: Env, live: bool = True) -> list[dict[str, Any]]:
    extra = " AND deleted_at IS NULL" if live else ""
    return await rows(
        env.c.engine,
        f"SELECT * FROM assets WHERE type = 'video'{extra} ORDER BY created_at, id",  # noqa: S608
    )


async def renders_charged(env: Env) -> int:
    async with AsyncSession(env.c.engine) as s:
        n: int = await mod("app.services.rate_limit").daily_count(
            s, f"quota:renders:{env.c.workspace_id}"
        )
        return n


async def state(env: Env, post_id: uuid.UUID) -> dict[str, Any]:
    """The post and variant fields a skipped or refused job must leave alone."""
    p = await post_of(env, post_id)
    v = await variant_of(env, post_id)
    return {
        "status": p["status"],
        "version": p["version"],
        "pending_job_id": p["pending_job_id"],
        "asset_id": v["asset_id"],
        "visual_reason": v["visual_reason"],
        "review_flags": v["review_flags"],
    }


def scene_ids(spec: SlideshowSpec, known: list[tuple[uuid.UUID, bytes]]) -> list[uuid.UUID]:
    by_bytes = {data: ident for ident, data in known}
    return [by_bytes[s.image] for s in spec.scenes]


def spy_check(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, list[dict[str, Any]]]]:
    """Records (asset, flags as stored) of every check_variant call."""
    calls: list[tuple[Any, list[dict[str, Any]]]] = []
    real = pg().check_variant

    async def spy(*a: Any, **kw: Any) -> Any:
        out = await real(*a, **kw)
        calls.append((kw["asset"], [f.model_dump(mode="json") for f in out]))
        return out

    monkeypatch.setattr(pg(), "check_variant", spy)
    return calls


def check_raises_on_video(monkeypatch: pytest.MonkeyPatch, times: int | None = None) -> list[int]:
    """check_variant raises (distinctive message) for a video asset, `times` times or forever."""
    count = [0]
    real = pg().check_variant

    async def boom(*a: Any, **kw: Any) -> Any:
        asset = kw["asset"]
        if asset is not None and asset.type == "video" and (times is None or count[0] < times):
            count[0] += 1
            raise RuntimeError("SECRET-CHECK-FAILURE")
        return await real(*a, **kw)

    monkeypatch.setattr(pg(), "check_variant", boom)
    return count


def valid_font(monkeypatch: pytest.MonkeyPatch) -> bytes:
    """A real font where the machine has one, else bytes plus a check_font that accepts them."""
    for path in FONT_PATHS:
        if Path(path).is_file():
            return Path(path).read_bytes()
    monkeypatch.setattr(mod("app.providers.video.ffmpeg"), "check_font", lambda data: None)
    return b"\x00\x01\x00\x00" + b"font-bytes"


async def reject(env: Env, post: uuid.UUID, reasons: list[str], version: int = 1) -> httpx.Response:
    r = await env.client.post(
        f"/v1/posts/{post}/reject",
        json={"base_version": version, "reasons": reasons, "note": None},
        headers=as_(env.token),
    )
    assert r.status_code == 200, r.text
    return r


async def retry(env: Env, post: uuid.UUID) -> httpx.Response:
    return await env.client.post(f"/v1/posts/{post}/retry", headers=as_(env.token))


# ---------------------------------------------------------------- FR-E2


class TestFR_E2:
    async def test_fr_e2_1_a_video_slot_with_photos_waits_for_its_render(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        ps = await photos(env, vr, 3)
        post = await write(env, vr)
        p = await post_of(env, post)
        assert p["status"] == "generating"
        (job,) = await jobs_of(env, "video_render")
        assert p["pending_job_id"] == job["id"]
        assert job["status"] == "queued"
        assert job["payload"] == {"post_id": str(post), "version": 1, "avoid": []}
        assert job["max_attempts"] == 3
        assert job["dedupe_key"] is None
        v = await variant_of(env, post)
        assert v["asset_id"] == ps[-1][0]  # the newest of equally used owner photos
        assert v["visual_source"] == "owner"
        assert v["ai_generated"] is False
        assert v["visual_reason"].endswith(VIDEO_PLANNED)

    async def test_fr_e2_2_a_video_slot_with_two_photos_is_one_image(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 2)
        post = await write(env, vr)
        assert (await post_of(env, post))["status"] == "needs_review"
        v = await variant_of(env, post)
        assert v["visual_reason"].endswith(ONE_IMAGE_FEW_PHOTOS)
        assert v["asset_id"] is not None
        assert await jobs_of(env, "video_render") == []

    async def test_fr_e2_2_a_generated_plan_is_one_image(
        self, env: Env, committed: Committed, tmp_path: Path
    ) -> None:
        await ready(env)
        await sql(env.c.engine, "UPDATE workspaces SET ai_images = 'allowed'")
        generic = json.dumps(canned_copy(shows_real=False))
        vr = VRig(committed, tmp_path, generic)
        await photos(env, vr, 4)
        post = await write(env, vr)
        assert (await post_of(env, post))["status"] == "needs_review"
        v = await variant_of(env, post)
        assert v["visual_source"] == "generated"
        assert v["visual_reason"].endswith(ONE_IMAGE_NO_REAL)
        assert await jobs_of(env, "video_render") == []

    async def test_fr_e2_2_a_carousel_slot_is_one_image(self, env: Env, vr: VRig) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr, fmt="carousel")
        assert (await post_of(env, post))["status"] == "needs_review"
        reason = (await variant_of(env, post))["visual_reason"]
        assert reason.endswith(ONE_IMAGE_CAROUSEL)
        assert "video" not in reason.lower()
        assert await jobs_of(env, "video_render") == []

    async def test_fr_e2_3_a_rejected_video_post_waits_for_a_new_render(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 4)
        post = await write(env, vr)
        assert (await render(env, vr))["status"] == "succeeded"
        assert (await post_of(env, post))["status"] == "needs_review"
        regen = uuid.UUID((await reject(env, post, ["off_brand"])).json()["pending_job_id"])
        await run_type(env, vr, "post_regeneration")
        assert (await job_row(env.c.engine, regen))["status"] == "succeeded"
        p = await post_of(env, post)
        assert (p["status"], p["version"]) == ("generating", 3)
        first, second = await jobs_of(env, "video_render")
        assert p["pending_job_id"] == second["id"] != first["id"]
        assert second["status"] == "queued"
        assert second["max_attempts"] == 3
        assert second["payload"] == {"post_id": str(post), "version": 3, "avoid": []}
        assert [e["kind"] for e in await events_of(env, post)] == ["reject", "regenerated"]

    async def test_fr_e2_4_photos_that_arrive_later_make_the_regeneration_a_video(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 2)
        post = await write(env, vr)
        assert (await post_of(env, post))["status"] == "needs_review"
        assert await jobs_of(env, "video_render") == []
        await add_asset(env, vr, "orange", source="owner")
        await add_asset(env, vr, "pink", source="owner")
        await reject(env, post, ["tone"])
        await run_type(env, vr, "post_regeneration")
        p = await post_of(env, post)
        assert (p["status"], p["version"]) == ("generating", 3)
        (job,) = await jobs_of(env, "video_render")
        assert p["pending_job_id"] == job["id"]
        assert job["payload"]["version"] == 3
        assert (await variant_of(env, post))["visual_reason"].endswith(VIDEO_PLANNED)

    async def test_fr_e2_5_a_bad_image_reject_avoids_the_old_scenes(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        ps = await photos(env, vr, 8)
        post = await write(env, vr)
        await render(env, vr)
        (old,) = await videos(env)
        old_scenes = json.loads(old["prompt_used"])
        assert len(old_scenes) == 5
        await reject(env, post, ["bad_image"])
        await run_type(env, vr, "post_regeneration")
        # The old video is superseded: no other variant uses it.
        (gone,) = await rows(
            env.c.engine, "SELECT deleted_at FROM assets WHERE id = :i", i=old["id"]
        )
        assert gone["deleted_at"] is not None
        v = await variant_of(env, post)
        assert str(v["asset_id"]) not in old_scenes
        assert v["asset_id"] in [i for i, _ in ps]
        p = await post_of(env, post)
        assert p["status"] == "generating"
        job = (await jobs_of(env, "video_render"))[-1]
        assert p["pending_job_id"] == job["id"]
        assert job["payload"]["avoid"] == old_scenes  # the old scenes are what the render avoids
        await render(env, vr)
        used = {s.image for s in vr.video.specs[-1].scenes}
        old_bytes = {data for ident, data in ps if str(ident) in old_scenes}
        assert used and used.isdisjoint(old_bytes)
        assert (await post_of(env, post))["status"] == "needs_review"

    async def test_fr_l6_the_renders_check_counts_towards_the_post(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 4)
        post = await write(env, vr)
        await sql(env.c.engine, "DELETE FROM usage_records")
        await render(env, vr)
        slots = await rows(
            env.c.engine,
            "SELECT u.slot_id = p.slot_id AS same FROM usage_records u, posts p WHERE p.id = :i",
            i=post,
        )
        assert [r["same"] for r in slots] == [True]

    @pytest.mark.parametrize("fails", [False, True])
    async def test_fr_g6_the_webhook_hears_of_a_video_post_once_it_can_be_reviewed(
        self, env: Env, vr: VRig, fails: bool
    ) -> None:
        async def broken(spec: SlideshowSpec, control: Any) -> None:
            raise ProviderError("ffmpeg_failed", retryable=False)

        await ready(env)
        await add_hook(env.c, ["post.needs_review"])
        await photos(env, vr, 4)
        await write(env, vr)
        assert await announced(env.c) == []
        vr.video.hook = broken if fails else None
        row = await render(env, vr)
        assert row["result"]["outcome"] == ("fallback" if fails else "rendered")
        assert await announced(env.c) == [("post.needs_review", "needs_review")]

    async def test_fr_e2_17_a_flagged_scene_photo_is_left_out(self, env: Env, vr: VRig) -> None:
        await ready(env)
        ps = await photos(env, vr, 6)
        post = await write(env, vr)
        vr.mod.flag = {ps[3][1]}  # p4: a scene of the first five, so p1 takes its place
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered"
        want = [ps[5][0], ps[4][0], ps[2][0], ps[1][0], ps[0][0]]
        assert scene_ids(vr.video.specs[0], ps) == want
        assert (await variant_of(env, post))["visual_reason"] == RENDERED.format(n=5)

    async def test_fr_e2_17_two_usable_photos_fall_back_without_a_render(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        ps = await photos(env, vr, 4)
        post = await write(env, vr)
        before = await state(env, post)
        vr.mod.flag = {ps[0][1], ps[1][1]}
        row = await render(env, vr)
        assert row["status"] == "succeeded"
        assert row["result"] == {"outcome": "fallback", "code": "too_few_photos"}
        assert vr.video.specs == []
        assert await renders_charged(env) == 0
        after = await state(env, post)
        assert after == {
            **before,
            "status": "needs_review",
            "pending_job_id": None,
            "visual_reason": FALLBACK["too_few_photos"],
        }

    async def test_fr_e2_17_moderation_that_cannot_run_falls_back_at_once(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 4)
        post = await write(env, vr)
        vr.registry.moderation = FakeModerationProvider(ProviderError("x", retryable=False))
        row = await render(env, vr)
        assert row["status"] == "succeeded"
        assert row["attempts"] == 1
        assert row["result"] == {"outcome": "fallback", "code": "moderation_unavailable"}
        assert vr.video.specs == []
        assert await renders_charged(env) == 0
        p = await post_of(env, post)
        assert (p["status"], p["pending_job_id"]) == ("needs_review", None)
        assert (await variant_of(env, post))["visual_reason"] == FALLBACK["moderation_unavailable"]

    async def test_fr_e2_17_a_retryable_moderation_error_retries_then_falls_back(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 4)
        post = await write(env, vr)
        vr.registry.moderation = FakeModerationProvider(ProviderError("x", retryable=True))
        for attempt in (1, 2):
            row = await render(env, vr)
            assert (row["status"], row["attempts"]) == ("queued", attempt)
            assert (await post_of(env, post))["status"] == "generating"
            assert await renders_charged(env) == 0
        row = await render(env, vr)
        assert (row["status"], row["attempts"]) == ("succeeded", 3)
        assert row["result"] == {"outcome": "fallback", "code": "moderation_unavailable"}
        assert vr.video.specs == []
        assert await renders_charged(env) == 0
        assert (await post_of(env, post))["status"] == "needs_review"

    async def test_fr_e2_17_the_video_check_sends_no_image_with_the_mp4_bytes(
        self, env: Env, vr: VRig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        await photos(env, vr, 5)
        await write(env, vr)
        checks = spy_check(monkeypatch)
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered"
        (asset, _) = checks[-1]
        assert asset.type == "video"
        assert [c for c in vr.mod.calls if c["image"] == MP4] == []

    async def test_fr_e2_18_status_branch_a_moved_post_keeps_its_variant(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 4)
        post = await write(env, vr)
        interim = (await variant_of(env, post))["asset_id"]

        async def move(spec: SlideshowSpec, control: Any) -> None:
            await sql(env.c.engine, "UPDATE posts SET status = 'rejected' WHERE id = :i", i=post)

        vr.video.hook = move
        row = await render(env, vr)
        assert row["status"] == "succeeded"
        assert row["result"] == {"outcome": "skipped"}
        assert (await variant_of(env, post))["asset_id"] == interim
        assert (await post_of(env, post))["status"] == "rejected"
        assert await videos(env) == []
        assert len(await videos(env, live=False)) == 1  # stored, then soft-deleted

    async def test_fr_e2_18_version_branch_a_bumped_post_keeps_its_variant(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 4)
        post = await write(env, vr)
        interim = (await variant_of(env, post))["asset_id"]

        async def bump(spec: SlideshowSpec, control: Any) -> None:
            await sql(env.c.engine, "UPDATE posts SET version = version + 1 WHERE id = :i", i=post)

        vr.video.hook = bump
        row = await render(env, vr)
        assert row["result"] == {"outcome": "skipped"}
        assert (await variant_of(env, post))["asset_id"] == interim
        assert (await post_of(env, post))["version"] == 2
        assert await videos(env) == []
        assert len(await videos(env, live=False)) == 1

    async def test_fr_e2_18_fallback_guard_a_moved_post_is_left_as_it_is(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 4)
        post = await write(env, vr)
        left: list[dict[str, Any]] = []

        async def move_then_fail(spec: SlideshowSpec, control: Any) -> None:
            await sql(
                env.c.engine,
                "UPDATE posts SET status = 'needs_review', pending_job_id = NULL WHERE id = :i",
                i=post,
            )
            await sql(
                env.c.engine,
                "UPDATE post_variants SET visual_reason = 'Edited meanwhile.' WHERE post_id = :i",
                i=post,
            )
            left.append(await state(env, post))
            raise ProviderError("ffmpeg_failed", retryable=False)

        vr.video.hook = move_then_fail
        row = await render(env, vr)
        assert row["status"] == "succeeded"
        assert row["result"] == {"outcome": "skipped"}
        assert await state(env, post) == left[0]

    async def test_fr_e2_18_cancel_guard_a_moved_post_is_left_as_it_is(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 4)
        post = await write(env, vr)
        left: list[dict[str, Any]] = []

        async def move_then_cancel(spec: SlideshowSpec, control: Any) -> None:
            await sql(
                env.c.engine,
                "UPDATE posts SET status = 'needs_review', pending_job_id = NULL WHERE id = :i",
                i=post,
            )
            await sql(
                env.c.engine,
                "UPDATE post_variants SET visual_reason = 'Edited meanwhile.' WHERE post_id = :i",
                i=post,
            )
            left.append(await state(env, post))
            await sql(
                env.c.engine,
                "UPDATE jobs SET cancel_requested = true WHERE id = :j",
                j=control.job_id,
            )
            await control.raise_if_cancelled()

        vr.video.hook = move_then_cancel
        row = await render(env, vr)
        assert row["status"] == "cancelled"
        assert await state(env, post) == left[0]


# ---------------------------------------------------------------- FR-F1


class TestFR_F1:
    async def test_fr_f1_6_scenes_follow_the_photo_ranking_and_usage(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        ps = await photos(env, vr, 6)
        ids = [i for i, _ in ps]  # p1..p6
        await write(env, vr, days=3)
        await render(env, vr)
        first = vr.video.specs[0]
        assert scene_ids(first, ps) == [ids[5], ids[4], ids[3], ids[2], ids[1]]
        assert [s.duration_s for s in first.scenes] == [3.0] * 5
        second_post = await write(env, vr, days=4)
        assert (await variant_of(env, second_post))["asset_id"] == ids[0]
        await render(env, vr)
        second = vr.video.specs[1]
        assert scene_ids(second, ps) == [ids[0], ids[5], ids[4], ids[3], ids[2]]
        assert [s.duration_s for s in second.scenes] == [3.0] * 5

    async def test_fr_f1_7_a_rendered_run_stores_and_attaches_the_video(
        self, env: Env, vr: VRig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        ps = await photos(env, vr, 6)
        checks = spy_check(monkeypatch)
        post = await write(env, vr, "instagram", days=3)
        await sql(
            env.c.engine,
            "UPDATE post_variants SET review_flags = review_flags || CAST(:f AS jsonb) "
            "WHERE post_id = :i",
            f=json.dumps([STALE]),
            i=post,
        )
        row = await render(env, vr)
        assert row["status"] == "succeeded"
        assert vr.video.specs[0].aspect == "9:16"
        (asset,) = await videos(env)
        assert row["result"] == {
            "outcome": "rendered",
            "post_id": str(post),
            "asset_id": str(asset["id"]),
        }
        assert (asset["type"], asset["ext"], asset["variant"]) == ("video", "mp4", "original")
        assert (asset["width"], asset["height"]) == SIZES["9:16"]
        assert asset["parent_id"] is None
        assert asset["created_by"] is None
        assert asset["source"] == "owner"
        assert asset["rights_confirmed_at"] is not None
        assert (asset["provider"], asset["model"]) == ("video_render", "slideshow")
        assert asset["name"] == f"slideshow-{post}-v1.mp4"
        assert asset["prompt_used"] is not None
        assert json.loads(asset["prompt_used"]) == [
            str(i) for i in scene_ids(vr.video.specs[0], ps)
        ]
        assert await vr.inner.get(key_of(env, asset["id"], "mp4")) == MP4
        v = await variant_of(env, post)
        assert v["asset_id"] == asset["id"]
        assert v["visual_reason"] == RENDERED.format(n=5)
        assert v["review_flags"] == checks[-1][1]
        assert checks[-1][0].type == "video"
        assert "warn:stale_flag" not in flag_keys(v)
        p = await post_of(env, post)
        assert (p["status"], p["pending_job_id"], p["version"]) == ("needs_review", None, 1)
        assert await events_of(env, post) == []
        # Facebook gets a square video.
        fb = await write(env, vr, "facebook", days=4)
        await render(env, vr)
        assert vr.video.specs[1].aspect == "1:1"
        assert (await variant_of(env, fb))["visual_reason"] == RENDERED.format(n=5)

    async def test_fr_f1_10_a_photo_over_the_pixel_cap_is_left_out(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        ps = await photos(env, vr, 5)
        post = await write(env, vr)
        await sql(
            env.c.engine,
            "UPDATE assets SET width = 7000, height = 6500 WHERE id = :i",  # 45.5 M pixels
            i=ps[2][0],
        )
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered"
        assert scene_ids(vr.video.specs[0], ps) == [ps[4][0], ps[3][0], ps[1][0], ps[0][0]]
        assert (await variant_of(env, post))["visual_reason"] == RENDERED.format(n=4)

    async def test_fr_f1_10_a_photo_whose_object_is_gone_is_left_out(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        ps = await photos(env, vr, 5)
        await write(env, vr)
        await vr.inner.delete(key_of(env, ps[2][0]))
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered"
        assert scene_ids(vr.video.specs[0], ps) == [ps[4][0], ps[3][0], ps[1][0], ps[0][0]]

    @needs_ffprobe
    async def test_fr_f1_24_real_ffmpeg_stores_a_playable_mp4(self, env: Env, vr: VRig) -> None:
        await ready(env)
        for colour in ("red", "green", "blue"):
            await add_raw(
                env,
                vr,
                _photo(colour),
                type="image",
                ext="png",
                source="owner",
                width=320,
                height=240,
            )
        await write(env, vr, "instagram")
        vr.video.inner = FfmpegSlideshowProvider()
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered", row["error"]
        (asset,) = await videos(env)
        data = await vr.inner.get(key_of(env, asset["id"], "mp4"))
        info = _probe(data)
        stream = next(s for s in info["streams"] if s["codec_type"] == "video")
        assert stream["codec_name"] == "h264"
        assert (stream["width"], stream["height"]) == (1080, 1920)
        expected = vr.video.specs[0].expected_duration_s
        assert abs(float(info["format"]["duration"]) - expected) <= 0.2


def _photo(colour: str) -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (320, 240), colour)
    ImageDraw.Draw(im).rectangle((40, 40, 200, 160), fill="white")
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def _probe(data: bytes) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "out.mp4"
        path.write_bytes(data)
        out = subprocess.run(  # noqa: S603
            [  # noqa: S607
                "ffprobe",
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_streams",
                "-show_format",
                str(path),
            ],
            capture_output=True,
            check=True,
            text=True,
        ).stdout
    info: dict[str, Any] = json.loads(out)
    return info


# ---------------------------------------------------------------- FR-F2


class TestFR_F2:
    async def test_fr_f2_8_the_text_layers_come_from_the_brand(
        self, env: Env, vr: VRig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env, name="Nori Kitchen")
        font = valid_font(monkeypatch)
        old_logo = png("red")
        new_logo = png("green")
        await add_raw(env, vr, old_logo, type="logo", ext="png")
        await add_raw(env, vr, new_logo, type="logo", ext="png")
        await add_raw(env, vr, png("blue"), type="logo", ext="png", deleted=True)  # newer, gone
        await add_raw(env, vr, font + b"\x00", type="font", ext="ttf")
        await add_raw(env, vr, font, type="font", ext="ttf")
        await add_raw(env, vr, b"wOF2" + b"\x00" * 40, type="font", ext="woff2")  # newer, no use
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id, ("instagram",))
        await photos(env, vr, 3)
        await write(env, vr, "instagram")
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered", row["error"]
        spec = vr.video.specs[0]
        assert spec.title == "Nori Kitchen"
        assert spec.handle == "@nori"
        assert spec.logo == new_logo
        assert spec.font == font
        assert spec.cta is None
        assert [s.caption for s in spec.scenes] == [None] * len(spec.scenes)

    async def test_fr_f2_8_without_a_logo_font_or_account_those_layers_are_none(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env, name="Nori Kitchen")
        await photos(env, vr, 3)
        await write(env, vr)
        await render(env, vr)
        spec = vr.video.specs[0]
        assert (spec.title, spec.handle, spec.logo, spec.font, spec.cta) == (
            "Nori Kitchen",
            None,
            None,
            None,
            None,
        )

    async def test_fr_f2_8_a_brand_name_over_80_characters_gives_no_title(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env, name="N" * 81)
        await photos(env, vr, 3)
        await write(env, vr)
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered", row["error"]
        assert vr.video.specs[0].title is None

    @pytest.mark.parametrize("handle", [None, "h" * 40])
    async def test_fr_f2_8_a_missing_or_too_long_handle_gives_none(
        self, handle: str | None, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await link_brand(env.c.engine, env.c.workspace_id, env.brand_id, ("instagram",))
        await sql(env.c.engine, "UPDATE social_accounts SET handle = :h", h=handle)
        await photos(env, vr, 3)
        await write(env, vr)
        await render(env, vr)
        assert vr.video.specs[0].handle is None  # "@" + 40 characters is over 40

    async def test_fr_f2_9_a_corrupt_font_and_logo_are_left_out_and_the_video_renders(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await add_raw(env, vr, b"\x00\x01\x00\x00" + b"garbage" * 20, type="font", ext="ttf")
        await add_raw(env, vr, b"\x89PNG\r\n\x1a\n" + b"garbage" * 20, type="logo", ext="png")
        await photos(env, vr, 3)
        post = await write(env, vr)
        row = await render(env, vr)
        assert row["status"] == "succeeded"
        assert row["result"]["outcome"] == "rendered", row["error"]
        spec = vr.video.specs[0]
        assert spec.font is None
        assert spec.logo is None
        assert await renders_charged(env) == 1
        assert (await post_of(env, post))["status"] == "needs_review"


# ---------------------------------------------------------------- FR-F8 and FR-L3


class TestFR_L3:
    async def test_fr_l3_11_the_render_is_charged_before_it_starts(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        await write(env, vr)
        seen: list[int] = []

        async def look(spec: SlideshowSpec, control: Any) -> None:
            seen.append(await renders_charged(env))

        vr.video.hook = look
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered"
        assert seen == [1]

    @pytest.mark.parametrize("change", ["status", "version"])
    async def test_fr_l3_11_a_skipped_job_charges_nothing_and_calls_no_provider(
        self, change: str, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        if change == "status":
            await sql(
                env.c.engine, "UPDATE posts SET status = 'needs_review' WHERE id = :i", i=post
            )
        else:
            await sql(env.c.engine, "UPDATE posts SET version = 2 WHERE id = :i", i=post)
        before = await state(env, post)
        row = await render(env, vr)
        assert row["status"] == "succeeded"
        assert row["result"] == {"outcome": "skipped"}
        assert vr.video.specs == []
        assert await renders_charged(env) == 0
        assert await state(env, post) == before
        assert await videos(env, live=False) == []

    async def test_fr_l3_11_a_storage_failure_that_clears_charges_each_attempt(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        vr.storage.fail_puts = 1
        row = await render(env, vr)
        assert (row["status"], row["attempts"]) == ("queued", 1)
        row = await render(env, vr)
        assert (row["status"], row["attempts"]) == ("succeeded", 2)
        assert row["result"]["outcome"] == "rendered"
        assert await renders_charged(env) == 2
        assert len(await videos(env, live=False)) == 1
        assert (await post_of(env, post))["status"] == "needs_review"

    async def test_fr_l3_12_over_the_cap_falls_back_to_the_photo(
        self, env: Env, vr: VRig, cap_one: None
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        await mod("app.services.quotas").charge(env.c.engine, env.c.workspace_id, "renders", 1)
        before = await state(env, post)
        row = await render(env, vr)
        assert row["status"] == "succeeded"
        assert row["result"] == {"outcome": "fallback", "code": "quota_exceeded"}
        assert vr.video.specs == []
        after = await state(env, post)
        assert after == {
            **before,
            "status": "needs_review",
            "pending_job_id": None,
            "visual_reason": FALLBACK["quota_exceeded"],
        }
        assert after["review_flags"] == before["review_flags"]
        assert after["version"] == 1
        assert await events_of(env, post) == []
        assert await videos(env, live=False) == []


class TestFR_F8:
    async def test_fr_f8_13_progress_lands_on_the_job_row(self, env: Env, vr: VRig) -> None:
        await ready(env)
        await photos(env, vr, 3)
        await write(env, vr)
        seen: list[int] = []

        async def report(spec: SlideshowSpec, control: Any) -> None:
            await control.set_progress(40)
            seen.append((await job_row(env.c.engine, control.job_id))["progress"])

        vr.video.hook = report
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered"
        assert seen == [40]

    async def test_fr_f8_14_a_cancel_inside_the_render_ends_the_job_cancelled(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        interim = (await variant_of(env, post))["asset_id"]

        async def cancel(spec: SlideshowSpec, control: Any) -> None:
            await sql(
                env.c.engine,
                "UPDATE jobs SET cancel_requested = true WHERE id = :j",
                j=control.job_id,
            )
            await control.raise_if_cancelled()

        vr.video.hook = cancel
        row = await render(env, vr)
        assert row["status"] == "cancelled"
        p = await post_of(env, post)
        assert (p["status"], p["pending_job_id"], p["version"]) == ("needs_review", None, 1)
        v = await variant_of(env, post)
        assert v["asset_id"] == interim
        assert v["visual_reason"] == FALLBACK["cancelled"]
        assert await videos(env) == []

    async def test_fr_f8_14_a_cancel_after_the_render_returns_also_ends_cancelled(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)

        async def cancel_and_return(spec: SlideshowSpec, control: Any) -> None:
            await sql(
                env.c.engine,
                "UPDATE jobs SET cancel_requested = true WHERE id = :j",
                j=control.job_id,
            )

        vr.video.hook = cancel_and_return
        row = await render(env, vr)
        assert row["status"] == "cancelled"
        assert (await post_of(env, post))["status"] == "needs_review"
        assert (await variant_of(env, post))["visual_reason"] == FALLBACK["cancelled"]
        assert await videos(env, live=False) == []

    async def test_fr_f8_15_a_failed_render_falls_back_and_logs_no_message(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        error = ProviderError("ffmpeg_failed", retryable=False)
        error.args = ("ffmpeg_failed SECRET-STDERR",)

        async def fail(spec: SlideshowSpec, control: Any) -> None:
            raise error

        vr.video.hook = fail
        with capture_logs() as logs:
            row = await render(env, vr)
        assert row["status"] == "succeeded"
        assert row["result"] == {"outcome": "fallback", "code": "render_failed"}
        p = await post_of(env, post)
        assert (p["status"], p["pending_job_id"]) == ("needs_review", None)
        assert (await variant_of(env, post))["visual_reason"] == FALLBACK["render_failed"]
        (entry,) = [x for x in logs if x["event"] == "video_render_fallback"]
        assert entry["log_level"] == "warning"
        assert entry["code"] == "render_failed"
        assert entry["error_code"] == "ffmpeg_failed"
        assert str(entry["post_id"]) == str(post)
        assert "SECRET-STDERR" not in repr(logs)

    async def test_fr_f8_15_bytes_that_are_not_an_mp4_give_output_invalid(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)

        async def junk(spec: SlideshowSpec, control: Any) -> RenderedVideo:
            return RenderedVideo(b"fake-mp4", 1080, 1920, 9.0, FPS, "h264")

        vr.video.hook = junk
        row = await render(env, vr)
        assert row["result"] == {"outcome": "fallback", "code": "output_invalid"}
        assert (await post_of(env, post))["status"] == "needs_review"
        assert (await variant_of(env, post))["visual_reason"] == FALLBACK["output_invalid"]
        assert await videos(env, live=False) == []
        assert list(vr.root.rglob("*.mp4")) == []

    async def test_fr_f8_15_a_check_that_raises_on_the_final_attempt_deletes_the_video(
        self, env: Env, vr: VRig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        check_raises_on_video(monkeypatch)
        await sql(env.c.engine, "UPDATE jobs SET attempts = 2 WHERE type = 'video_render'")
        with capture_logs() as logs:
            row = await render(env, vr)
        assert (row["status"], row["attempts"]) == ("succeeded", 3)
        assert row["result"] == {"outcome": "fallback", "code": "render_failed"}
        assert (await post_of(env, post))["status"] == "needs_review"
        assert await videos(env) == []
        assert len(await videos(env, live=False)) == 1  # stored, then soft-deleted
        (entry,) = [x for x in logs if x["event"] == "video_render_fallback"]
        assert entry["error_code"] == "RuntimeError"
        assert "SECRET-CHECK-FAILURE" not in repr(logs)

    async def test_fr_f8_16_a_storage_that_always_fails_ends_in_the_fallback(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        vr.storage.fail_puts = -1
        for attempt in (1, 2):
            row = await render(env, vr)
            assert (row["status"], row["attempts"]) == ("queued", attempt)
            assert (await post_of(env, post))["status"] == "generating"
        row = await render(env, vr)
        assert (row["status"], row["attempts"]) == ("succeeded", 3)
        assert row["result"] == {"outcome": "fallback", "code": "render_failed"}
        assert (await post_of(env, post))["status"] == "needs_review"
        assert await videos(env, live=False) == []
        assert list(vr.root.rglob("*.mp4")) == []
        assert await renders_charged(env) == 3

    async def test_fr_f8_19_a_retry_reuses_the_stored_video(
        self, env: Env, vr: VRig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        ps = await photos(env, vr, 5)
        post = await write(env, vr)
        check_raises_on_video(monkeypatch, times=1)
        first = await render(env, vr)
        assert (first["status"], first["attempts"]) == ("queued", 1)
        seen = len(vr.mod.calls)
        assert (await post_of(env, post))["status"] == "generating"
        second = await render(env, vr)
        assert (second["status"], second["attempts"]) == ("succeeded", 2)
        assert second["result"]["outcome"] == "rendered"
        assert len(vr.video.specs) == 1
        assert await renders_charged(env) == 1
        (asset,) = await videos(env)
        assert asset["name"] == f"slideshow-{post}-v1.mp4"
        assert second["result"]["asset_id"] == str(asset["id"])
        scene_bytes = {data for _, data in ps}
        assert [c for c in vr.mod.calls[seen:] if c["image"] in scene_bytes] == []
        assert (await variant_of(env, post))["asset_id"] == asset["id"]

    @pytest.mark.parametrize("marked", [False, True])
    async def test_fr_f8_19_a_member_uploaded_video_of_the_same_name_is_not_reused(
        self, marked: bool, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        member = await scalar(
            env.c.engine,
            "SELECT user_id FROM memberships WHERE workspace_id = :w LIMIT 1",
            w=env.c.workspace_id,
        )
        extra: dict[str, Any] = {"provider": "video_render", "model": "slideshow"} if marked else {}
        uploaded = await add_raw(
            env,
            vr,
            MP4 + b"uploaded",
            type="video",
            ext="mp4",
            name=f"slideshow-{post}-v1.mp4",
            width=None,
            height=None,
            created_by=member,
            **extra,
        )
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered"
        assert len(vr.video.specs) == 1
        v = await variant_of(env, post)
        assert v["asset_id"] != uploaded
        assert row["result"]["asset_id"] == str(v["asset_id"])
        (mine,) = [a for a in await videos(env) if a["id"] == v["asset_id"]]
        assert mine["created_by"] is None

    @pytest.mark.parametrize("end", ["dead", "cancelled", "cancel_requested"])
    async def test_fr_f8_20_retry_requeues_a_render_that_did_not_deliver(
        self, end: str, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        (lost,) = await jobs_of(env, "video_render")
        old_avoid = str(uuid.uuid4())
        await sql(
            env.c.engine,
            "UPDATE jobs SET payload = jsonb_set(payload, '{avoid}', CAST(:a AS jsonb)) "
            "WHERE id = :i",
            a=json.dumps([old_avoid]),
            i=lost["id"],
        )
        if end == "cancel_requested":
            await sql(
                env.c.engine,
                "UPDATE jobs SET status = 'running', cancel_requested = true,"
                " locked_until = now() + interval '1 hour' WHERE id = :i",
                i=lost["id"],
            )
        else:
            await sql(
                env.c.engine, "UPDATE jobs SET status = :s WHERE id = :i", s=end, i=lost["id"]
            )
        r = await retry(env, post)
        assert r.status_code == 200, r.text
        assert set(r.json()) == {"post", "job_id"}
        new = uuid.UUID(r.json()["job_id"])
        assert new != lost["id"]
        p = await post_of(env, post)
        assert p["pending_job_id"] == new
        assert p["status"] == "generating"
        job = await job_row(env.c.engine, new)
        assert (job["type"], job["status"], job["max_attempts"]) == ("video_render", "queued", 3)
        assert job["payload"] == {
            "post_id": str(post),
            "version": p["version"],
            "avoid": [old_avoid],
        }
        again = await retry(env, post)
        assert uuid.UUID(again.json()["job_id"]) == new  # now it waits for the new one
        assert len(await jobs_of(env, "video_render")) == 2

    @pytest.mark.parametrize("end", ["dead", "purged", "cancelled"])
    async def test_fr_f8_the_tick_finishes_a_lost_render_on_its_photo(
        self, end: str, env: Env, vr: VRig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        interim = (await variant_of(env, post))["asset_id"]
        # The first attempt stores its video and fails after that; then the job is lost.
        check_raises_on_video(monkeypatch)
        job = await render(env, vr)
        assert len(await videos(env)) == 1
        if end == "purged":
            await sql(env.c.engine, "DELETE FROM jobs WHERE id = :i", i=job["id"])
        else:
            error = json.dumps({"code": "lease_expired", "message": "m"})
            await sql(
                env.c.engine,
                "UPDATE jobs SET status = :s, error = CAST(:e AS jsonb) WHERE id = :i",
                s=end,
                e=error,
                i=job["id"],
            )
        with capture_logs() as logs:
            await mod("app.services.review").recover(env.c.engine)
        code = "cancelled" if end == "cancelled" else "render_failed"
        (entry,) = [e for e in logs if e["event"] == "video_render_fallback"]
        assert (entry["post_id"], entry["code"]) == (str(post), code)
        assert entry["error_code"] == (None if end == "purged" else "lease_expired")
        p = await post_of(env, post)
        assert (p["status"], p["version"], p["pending_job_id"]) == ("needs_review", 1, None)
        v = await variant_of(env, post)
        assert (v["asset_id"], v["visual_reason"]) == (interim, FALLBACK[code])
        assert await videos(env) == []
        assert len(vr.video.specs) == 1  # never rendered again

    @pytest.mark.parametrize("live", ["queued", "running"])
    async def test_fr_f8_the_tick_leaves_a_render_that_is_still_coming(
        self, live: str, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        await sql(env.c.engine, "UPDATE jobs SET status = :s WHERE type = 'video_render'", s=live)
        before = await state(env, post)
        await mod("app.services.review").recover(env.c.engine)
        assert await state(env, post) == before

    @pytest.mark.parametrize("live", ["queued", "running"])
    async def test_fr_f8_20_retry_returns_a_render_that_is_still_coming(
        self, live: str, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        (job,) = await jobs_of(env, "video_render")
        if live == "running":
            await sql(
                env.c.engine,
                "UPDATE jobs SET status = 'running', locked_until = now() + interval '1 hour' "
                "WHERE id = :i",
                i=job["id"],
            )
        r = await retry(env, post)
        assert r.status_code == 200, r.text
        assert uuid.UUID(r.json()["job_id"]) == job["id"]
        assert len(await jobs_of(env, "video_render")) == 1
        assert (await post_of(env, post))["pending_job_id"] == job["id"]

    def test_fr_f8_26_claude_md_documents_the_video_render(self) -> None:
        text = CLAUDE_MD.read_text(encoding="utf-8")
        for needle in (
            "app/services/video_render.py",
            "video_render",
            "build_video",
            "VIDEO_ASPECT",
            "video_max_bytes",
            "generating",
            "RENDER_PROVIDER",
        ):
            assert needle in text, needle
        review = " ".join(text.split("\n- Review (")[1].split("\n- ")[0].split())
        assert any("`/retry`" in s and "generating" in s for s in review.split(". "))

    def test_fr_f8_26_the_runbook_covers_recovery_and_fallbacks(self) -> None:
        paragraphs = re.split(r"\n\s*\n", RUNBOOK_MD.read_text(encoding="utf-8"))
        assert [
            p for p in paragraphs if "POST /v1/posts/{post_id}/retry" in p and "generating" in p
        ]
        assert [p for p in paragraphs if "video_render_fallback" in p and "ffprobe_not_found" in p]
        assert [p for p in paragraphs if "`CAP_RENDERS_PER_DAY`" in p and "video_render" in p]

    def test_fr_l3_26_the_caps_docs_name_the_video_render_exception(self) -> None:
        text = CLAUDE_MD.read_text(encoding="utf-8")
        caps = " ".join(text.split("\n- Caps (FR-L3)")[1].split("\n- ")[0].split())
        assert "video_render" in caps
        assert "fallback" in caps
        runbook = RUNBOOK_MD.read_text(encoding="utf-8")
        assert "defined but not enforced" not in runbook
        paragraphs = re.split(r"\n\s*\n", runbook)
        caps_paragraphs = [p for p in paragraphs if "ends `dead`" in p]
        assert caps_paragraphs
        assert any(
            all(n in p for n in ("video_render", "fallback", "succeeded")) for p in caps_paragraphs
        )


# ---------------------------------------------------------------- round 2 (verified findings)


class TestFR_F8_Round2:
    async def test_fr_l3_12_the_requests_cap_in_the_check_falls_back_on_attempt_1(
        self, env: Env, vr: VRig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        interim = (await variant_of(env, post))["asset_id"]
        real = pg().check_variant
        quota = mod("app.core.errors").AppError("quota_exceeded", 429, "Daily limit.")

        async def capped(*a: Any, **kw: Any) -> Any:
            if kw["asset"] is not None and kw["asset"].type == "video":
                raise quota  # the gate's claims check hit CAP_REQUESTS_PER_DAY
            return await real(*a, **kw)

        monkeypatch.setattr(pg(), "check_variant", capped)
        row = await render(env, vr)
        assert (row["status"], row["attempts"]) == ("succeeded", 1)
        assert row["result"] == {"outcome": "fallback", "code": "request_limit"}
        p = await post_of(env, post)
        assert (p["status"], p["pending_job_id"]) == ("needs_review", None)
        v = await variant_of(env, post)
        assert v["asset_id"] == interim
        assert v["visual_reason"] == (
            "Planned as a video, but today's request limit is reached, so it is one photo."
        )
        assert await videos(env) == []

    async def test_fr_f8_20_a_cancelled_job_does_not_undo_the_retry(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        (first,) = await jobs_of(env, "video_render")
        retried: list[uuid.UUID] = []

        async def cancel_then_retry(spec: SlideshowSpec, control: Any) -> None:
            if control.job_id != first["id"]:
                return
            await sql(
                env.c.engine,
                "UPDATE jobs SET cancel_requested = true WHERE id = :j",
                j=control.job_id,
            )
            r = await retry(env, post)
            assert r.status_code == 200, r.text
            retried.append(uuid.UUID(r.json()["job_id"]))
            await control.raise_if_cancelled()

        vr.video.hook = cancel_then_retry
        row = await render(env, vr)
        assert row["status"] == "cancelled"
        p = await post_of(env, post)
        assert (p["status"], p["pending_job_id"]) == ("generating", retried[0])
        assert await videos(env) == []
        again = await render(env, vr)
        assert again["id"] == retried[0]
        assert again["result"]["outcome"] == "rendered"
        assert (await post_of(env, post))["status"] == "needs_review"

    async def test_fr_f8_14_a_cancel_during_an_early_error_falls_back(
        self, env: Env, vr: VRig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await ready(env)
        await photos(env, vr, 3)
        post = await write(env, vr)
        real = pg().check_variant

        async def cancel_then_fail(*a: Any, **kw: Any) -> Any:
            if kw["asset"] is not None and kw["asset"].type == "video":
                await sql(
                    env.c.engine,
                    "UPDATE jobs SET cancel_requested = true WHERE id = :j",
                    j=kw["job_id"],
                )
                raise RuntimeError("SECRET-CHECK-FAILURE")
            return await real(*a, **kw)

        monkeypatch.setattr(pg(), "check_variant", cancel_then_fail)
        row = await render(env, vr)
        assert (row["status"], row["attempts"]) == ("cancelled", 1)
        p = await post_of(env, post)
        assert (p["status"], p["pending_job_id"]) == ("needs_review", None)
        assert (await variant_of(env, post))["visual_reason"] == FALLBACK["cancelled"]
        assert await videos(env) == []

    async def test_fr_c4_deleting_a_scene_photo_deletes_its_video_and_blocks_the_post(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        ps = await photos(env, vr, 6)  # five scenes and one photo outside the video
        post = await write(env, vr)
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered"
        scene = scene_ids(vr.video.specs[0], ps)[1]
        unused = next(i for i, _ in ps if i not in scene_ids(vr.video.specs[0], ps))
        r = await env.client.delete(f"/v1/assets/{unused}", headers=as_(env.token))
        assert r.status_code == 204, r.text
        assert len(await videos(env)) == 1  # a photo outside the video leaves it alone
        r = await env.client.delete(f"/v1/assets/{scene}", headers=as_(env.token))
        assert r.status_code == 204, r.text
        assert await videos(env) == []
        r = await env.client.post(
            f"/v1/posts/{post}/approve", json={"base_version": 1}, headers=as_(env.token)
        )
        assert r.status_code == 409, r.text
        assert r.json()["error"]["code"] == "post_blocked"
        assert "block:no_visual" in r.json()["error"]["details"]["flags"]

    async def test_fr_c4_a_scene_photo_deleted_during_the_render_falls_back(
        self, env: Env, vr: VRig
    ) -> None:
        await ready(env)
        ps = await photos(env, vr, 3)
        post = await write(env, vr)
        interim = (await variant_of(env, post))["asset_id"]

        async def delete_a_scene(spec: SlideshowSpec, control: Any) -> None:
            scene = scene_ids(spec, ps)[1]  # not the interim photo
            r = await env.client.delete(f"/v1/assets/{scene}", headers=as_(env.token))
            assert r.status_code == 204, r.text

        vr.video.hook = delete_a_scene
        row = await render(env, vr)
        assert row["result"] == {"outcome": "fallback", "code": "photo_deleted"}
        v = await variant_of(env, post)
        assert v["asset_id"] == interim
        assert v["visual_reason"] == (
            "Planned as a video, but one of its photos was deleted, so it is one photo."
        )
        assert await videos(env) == []

    async def test_fr_e2_17_a_flagged_logo_is_left_out(self, env: Env, vr: VRig) -> None:
        await ready(env)
        logo = png("white")
        await add_raw(env, vr, logo, type="logo", ext="png")
        await photos(env, vr, 3)
        await write(env, vr)
        vr.mod.flag = {logo}
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered"
        assert vr.video.specs[0].logo is None
        vr.mod.flag = set()
        await add_raw(env, vr, png("black"), type="logo", ext="png")
        await write(env, vr, days=4)
        await render(env, vr)
        assert vr.video.specs[1].logo == png("black")
