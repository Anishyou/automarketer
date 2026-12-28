"""Worker entry point (`python -m app.worker`)."""

import asyncio
import functools
import signal
from collections.abc import Mapping

import structlog
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.logging import configure_logging
from app.core.security import SecretBox, secret_box
from app.core.sentry import init_sentry
from app.core.settings import get_settings
from app.core.tracing import flush, init_tracing
from app.domain.strategy import Platform
from app.providers.aggregator import AggregatorClient, build_aggregator
from app.providers.publishers import build_publishers
from app.providers.publishers.base import Publisher
from app.providers.storage import build_storage
from app.providers.storage.base import Storage
from app.services import retention, workspace_deletion
from app.workers import scheduler
from app.workers.handlers import HANDLERS, Handler
from app.workers.runner import Worker

log = structlog.get_logger()


async def tick(
    engine: AsyncEngine,
    *,
    publishers: Mapping[Platform, Publisher],
    storage: Storage,
    aggregator: AggregatorClient,
    box: SecretBox,
) -> dict[str, int]:
    """The scheduler's step, then the daily cleanup (NFR-S8) and the workspaces to delete (FR-L5).
    Their errors are logged and never raised, and never hide the scheduler's own."""
    failure: Exception | None = None
    out: dict[str, int] = {}
    try:
        out |= await scheduler.tick(engine, publishers=publishers)
    except Exception as exc:
        failure = exc
    try:
        out |= await retention.run_daily(engine, storage)
    except Exception as exc:
        log.error("retention_failed", error=type(exc).__name__)
    try:
        out["workspaces_deleted"] = await workspace_deletion.run_due(
            engine, storage, aggregator, box
        )
    except Exception as exc:
        log.error("workspace_deletion_failed", error=type(exc).__name__)
    if failure is not None:
        raise failure
    return out


async def main(*, handlers: Mapping[str, Handler] = HANDLERS, tick_interval: float = 30) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    init_sentry(settings, "worker")
    init_tracing(settings, "worker")
    # hide_parameters: bind values (password hashes, tokens) stay out of error text,
    # which reaches the logs and Sentry.
    engine = create_async_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)
    storage = build_storage(settings)
    publishers = build_publishers(settings, storage)
    worker = Worker(
        engine,
        handlers=handlers,
        tick=functools.partial(
            tick,
            publishers=publishers,
            storage=storage,
            aggregator=build_aggregator(settings),
            box=secret_box(settings),
        ),
        tick_interval=tick_interval,
    )
    loop = asyncio.get_running_loop()
    # SIGTERM/SIGINT: finish the in-flight job, claim nothing new, exit 0 (NFR-R3).
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, worker.stop)
        except NotImplementedError:  # Windows event loops have no add_signal_handler
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(worker.stop))
    try:
        await worker.run()
    finally:
        await engine.dispose()
        await asyncio.to_thread(flush)


if __name__ == "__main__":
    asyncio.run(main())
