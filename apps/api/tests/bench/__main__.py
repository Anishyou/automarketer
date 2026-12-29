"""`make bench` (NFR-P1, NFR-P3): measures the performance targets on this machine and exits 1 when
one is missed. It works in a database of its own next to DATABASE_URL's, dropped at the end, on the
fake providers, so the times are ours alone: a model's, a partner's or a website's own time comes on
top. What is measured runs on two CPUs, where the system can pin it, and the requests come from the
others if there are any; Postgres runs anywhere."""

import argparse
import asyncio
import io
import logging
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from PIL import Image
from sqlalchemy import make_url, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from alembic import command
from app.core.logging import configure_logging
from app.core.settings import Settings
from app.domain.posts import Post
from app.providers.image.base import PromptSpec
from app.providers.registry import build_registry
from app.providers.storage import build_storage
from app.providers.video.base import Scene, SlideshowSpec
from app.providers.video.ffmpeg import FfmpegSlideshowProvider
from app.services import image_generation
from app.services.brand_intake.crawl import crawl
from app.workers.handlers import HANDLERS
from app.workers.runner import Worker
from tests.bench.data import BRAND, WORKSPACE, Size, fill, token
from tests.e2e import guard
from tests.fixtures.crawl_site import many_pages_site
from tests.helpers import alembic_config, link_brand

RPS = 50
USERS = 20  # enough that no one meets the per-user request limit (NFR-S7)
PULLS = 1000
CPUS = sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else []
PATHS = [
    "/v1/me",
    "/v1/workspaces/{w}/review-queue",
    "/v1/workspaces/{w}/brands",
    "/v1/workspaces/{w}/audit",
    "/v1/workspaces/{w}/usage",
    "/v1/brands/{b}/posts",
    "/v1/brands/{b}/assets",
    "/v1/brands/{b}/calendar",
    "/v1/brands/{b}/learnings",
    "/v1/brands/{b}/analytics/overview",
    "/v1/brands/{b}/analytics/breakdown",
    "/v1/brands/{b}/analytics/top-posts",
    "/v1/posts/{p}",
]

Result = tuple[str, float, float | None, str]  # what, measured, target (if it has one), unit


def pin(first: bool) -> None:
    """This process, and those it starts from now on, on the first two CPUs or on the others."""
    if CPUS:
        os.sched_setaffinity(0, CPUS[:2] if first else CPUS[2:] or CPUS)


@asynccontextmanager
async def database(url: str) -> AsyncIterator[str]:
    base = make_url(url)
    name = f"bench_{uuid.uuid4().hex[:8]}"
    admin = create_async_engine(base, isolation_level="AUTOCOMMIT")
    try:
        async with admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        try:
            yield base.set(database=name).render_as_string(hide_password=False)
        finally:
            async with admin.connect() as conn:
                await conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    finally:
        await admin.dispose()


@asynccontextmanager
async def server(url: str) -> AsyncIterator[str]:
    """The API as docs/RUNBOOK.md says to run it on two CPUs: a process for each."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    args = [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)]
    process = subprocess.Popen(  # noqa: S603, ASYNC220
        [*args, "--log-level", "warning"],
        env={**os.environ, "DATABASE_URL": url, "LOG_LEVEL": "ERROR", "WEB_CONCURRENCY": "2"},
    )
    base = f"http://127.0.0.1:{port}"
    try:
        async with httpx.AsyncClient() as client:
            for _ in range(150):
                try:
                    await client.get(f"{base}/health")
                    break
                except httpx.TransportError:
                    await asyncio.sleep(0.2)
            else:
                raise SystemExit("bench: the API did not start")
        yield base
    finally:
        process.terminate()
        process.wait(timeout=20)


async def api(url: str, post: uuid.UUID, seconds: int) -> list[Result]:
    """RPS requests a second whatever the answers take, over the reads the app makes most."""
    took: dict[str, list[float]] = defaultdict(list)
    paths = [p.format(w=WORKSPACE, b=BRAND, p=post) for p in PATHS]
    async with server(url) as base, httpx.AsyncClient(base_url=base, timeout=30) as client:

        async def one(n: int) -> None:
            path = PATHS[n % len(PATHS)]
            headers = {"Cookie": f"am_session={token(n % USERS)}"}
            start = time.perf_counter()
            r = await client.get(paths[n % len(PATHS)], headers=headers)
            if r.status_code != 200:
                raise SystemExit(f"bench: {path} answered {r.status_code}")
            took[path].append((time.perf_counter() - start) * 1000)

        pin(first=False)
        for n in range(len(PATHS)):
            await one(n)  # the first ones open connections and compile queries
        took.clear()
        start = time.perf_counter()
        async with asyncio.TaskGroup() as tg:
            for n in range(RPS * seconds):
                await asyncio.sleep(max(0.0, start + n / RPS - time.perf_counter()))
                tg.create_task(one(n))
    pin(first=True)
    everything = [ms for values in took.values() for ms in values]
    return [
        (f"p95 at {RPS} requests/s, all", _p95(everything), 300, "ms"),
        *((f"  {path}", _p95(took[path]), None, "ms") for path in PATHS),
    ]


def _p95(values: list[float]) -> float:
    return statistics.quantiles(values, n=20)[-1]


async def crawl_site() -> None:
    # The real wait between two requests to one host: most of a crawl's time.
    client = many_pages_site(20).client(min_host_interval=1.0)
    try:
        result = await crawl(client, "https://example.com/", user_agent="AutoMarketerBot/1.0")
    finally:
        await client.aclose()
    if len(result.pages) != 15:
        raise SystemExit(f"bench: crawled {len(result.pages)} pages")


class Control:
    async def set_progress(self, pct: int) -> None:
        return None

    async def raise_if_cancelled(self) -> None:
        return None


def photo() -> bytes:
    out = io.BytesIO()
    noise = Image.effect_noise((540, 675), 60).convert("RGB").resize((2160, 2700))
    noise.save(out, "JPEG", quality=90)
    return out.getvalue()


async def render_video() -> None:
    image = photo()
    scenes = [Scene(image=image, duration_s=3.5, caption=f"Scene {n}") for n in range(9)]
    spec = SlideshowSpec(aspect="9:16", scenes=scenes, title="Tonkotsu tonight", handle="@nori")
    video = await FfmpegSlideshowProvider().render(spec, Control())
    if video.duration_s < 29:
        raise SystemExit(f"bench: rendered {video.duration_s:.0f} s")


async def make_image(engine: AsyncEngine, settings: Settings) -> None:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        await image_generation.generate(
            db,
            build_storage(settings),
            build_registry(settings, engine),
            workspace_id=WORKSPACE,
            brand_id=BRAND,
            specs=[PromptSpec(subject="A bowl of ramen", aspect="4:5")],
        )


async def pull_metrics(engine: AsyncEngine) -> None:
    """One worker, PULLS live posts, their two-week numbers."""
    worker = Worker(engine, handlers=HANDLERS)
    for _ in range(PULLS):
        await worker.run_once()
    async with engine.connect() as conn:
        n = await conn.scalar(text("SELECT count(*) FROM metric_snapshots WHERE horizon = '14d'"))
    if n != PULLS:
        raise SystemExit(f"bench: stored {n} of {PULLS} snapshots")


async def queue_pulls(engine: AsyncEngine) -> None:
    await link_brand(engine, WORKSPACE, BRAND, ())
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "WITH a AS (UPDATE publish_attempts SET via_aggregator = true WHERE id IN ("
                " SELECT a.id FROM publish_attempts a JOIN posts p ON p.id = a.post_id"
                " WHERE p.brand_id = :b ORDER BY a.id DESC LIMIT :n) RETURNING id)"
                " INSERT INTO jobs (id, workspace_id, type, payload) SELECT gen_random_uuid(), :w,"
                " 'metrics_pull', jsonb_build_object('publish_attempt_id', id, 'horizon', '14d')"
                " FROM a"
            ),
            {"b": BRAND, "w": WORKSPACE, "n": PULLS},
        )


async def timed(what: str, target: float, work: Callable[[], Awaitable[None]]) -> Result:
    start = time.perf_counter()
    await work()
    return what, time.perf_counter() - start, target, "s"


async def run(settings: Settings, seconds: int) -> list[Result]:
    async with database(settings.database_url) as url:
        await asyncio.to_thread(command.upgrade, alembic_config(url), "head")
        engine = create_async_engine(url)
        try:
            async with engine.begin() as conn:
                await fill(conn, Size(brands=50, posts=1200, others=200, users=USERS))
                post = (await conn.scalars(select(Post.id).where(Post.brand_id == BRAND))).first()
            assert post is not None
            results = await api(url, post, seconds)
            results.append(await timed("Crawl of 15 pages", 60, crawl_site))
            results.append(
                await timed("One AI image, stored", 90, lambda: make_image(engine, settings))
            )
            results.append(await timed("30 s video, rendered", 180, render_video))
            await queue_pulls(engine)
            results.append(
                await timed(f"Metrics of {PULLS} posts", 600, lambda: pull_metrics(engine))
            )
            return results
        finally:
            await engine.dispose()


def report(results: list[Result]) -> bool:
    """Prints the table; whether every target was met."""
    ok = True
    for what, measured, target, unit in results:
        line = f"{what:<48}{measured:>9.1f} {unit}"
        if target is not None:
            met = measured <= target
            ok = ok and met
            line += f" of {target:g} {unit}: {'ok' if met else 'MISSED'}"
        print(line)
    return ok


def main() -> None:
    settings = guard()
    logging.disable(logging.INFO)
    configure_logging("ERROR")
    parser = argparse.ArgumentParser(prog="python -m tests.bench")
    parser.add_argument("--seconds", type=int, default=20, help="how long the API gets requests")
    args = parser.parse_args()
    pin(first=True)
    with tempfile.TemporaryDirectory(prefix="automarketer-bench-") as root:
        own = settings.model_copy(
            update={"storage_backend": "local", "storage_local_root": Path(root)}
        )
        ok = report(asyncio.run(run(own, args.seconds)))
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
