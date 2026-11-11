"""Worker entry point (`python -m app.worker`)."""

import asyncio
import functools
import signal

from sqlalchemy.ext.asyncio import create_async_engine

from app.core.logging import configure_logging
from app.core.sentry import init_sentry
from app.core.settings import get_settings
from app.providers.publishers import build_publishers
from app.providers.storage import build_storage
from app.workers import scheduler
from app.workers.runner import Worker


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    init_sentry(settings, "worker")
    # hide_parameters: bind values (password hashes, tokens) stay out of error text,
    # which reaches the logs and Sentry.
    engine = create_async_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)
    publishers = build_publishers(settings, build_storage(settings))
    worker = Worker(engine, tick=functools.partial(scheduler.tick, publishers=publishers))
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


if __name__ == "__main__":
    asyncio.run(main())
