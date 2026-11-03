"""Job handlers by type. A handler must be idempotent (NFR-R1) and call ctx.raise_if_cancelled()
between steps (FR-K3)."""

from collections.abc import Awaitable, Callable
from typing import Any

from app.workers.handlers import crawl, noop
from app.workers.queue import JobContext

Handler = Callable[[JobContext, dict[str, Any]], Awaitable[dict[str, Any] | None]]

HANDLERS: dict[str, Handler] = {"noop": noop.run, "crawl": crawl.run}
