"""Worker entry point (`python -m app.worker`)."""

import asyncio


async def main() -> None:
    # shortcut: idles until app/workers/queue.py exists (backlog: jobs platform job).
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
