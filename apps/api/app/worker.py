"""Worker entry point (`python -m app.worker`)."""

import asyncio

from app.core.logging import configure_logging
from app.core.settings import get_settings


async def main() -> None:
    configure_logging(get_settings().log_level)
    # shortcut: idles until app/workers/queue.py exists (backlog: jobs platform job).
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
