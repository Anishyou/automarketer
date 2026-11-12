"""The e2e worker (`python -m tests.e2e.worker --outbox <path>`): the real worker with every HTTP
handler on the example.com fixture site, digests appended to a JSONL outbox, and a 1 s tick."""

import argparse
import asyncio
import functools
import inspect
import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app import worker
from app.core.safe_http import SafeHttpClient
from app.providers.email.base import Email, EmailProvider
from app.workers.handlers import HANDLERS, Handler
from tests.e2e import guard
from tests.fixtures.crawl_site import default_site


class OutboxEmail(EmailProvider):
    """Appends each email as one JSON line; the journey reads the digest from this file."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    async def send(self, email: Email) -> None:
        line = json.dumps(
            {"to": email.to, "subject": email.subject, "text": email.text, "html": email.html},
            ensure_ascii=False,
        )
        await asyncio.to_thread(self._append, (line + "\n").encode())

    def _append(self, data: bytes) -> None:
        # Binary append in one write: no newline translation, no interleaved half lines.
        with self.path.open("ab") as f:
            f.write(data)


def bind(handler: Handler, **keywords: object) -> Handler:
    # Handler has no keyword parameters; the ones bound here are each handler's own extras.
    func: Callable[..., Any] = handler
    return functools.partial(func, **keywords)


def e2e_handlers(
    base: Mapping[str, Handler], client: SafeHttpClient, email: EmailProvider
) -> dict[str, Handler]:
    """`base` with `client` bound into every handler that takes one and `email` into digest."""
    return {
        **base,
        **{
            key: bind(h, client=client)
            for key, h in base.items()
            if "client" in inspect.signature(h).parameters
        },
        "digest": bind(base["digest"], email=email),
    }


async def start(database_url: str, outbox: Path) -> None:
    client = default_site().client()
    engine = create_async_engine(database_url, hide_parameters=True)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    finally:
        await engine.dispose()
    print("e2e worker ready", flush=True)
    try:
        await worker.main(
            handlers=e2e_handlers(HANDLERS, client, OutboxEmail(outbox)), tick_interval=1
        )
    finally:
        await client.aclose()


def main() -> None:
    settings = guard()
    parser = argparse.ArgumentParser(prog="python -m tests.e2e.worker")
    parser.add_argument("--outbox", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(start(settings.database_url, args.outbox))


if __name__ == "__main__":
    main()
