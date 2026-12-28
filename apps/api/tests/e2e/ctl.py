"""The journey's controls (`python -m tests.e2e.ctl <command> …`); the only way it moves time.

digest-due <brand_id>          the brand's digest is due (an hour back absorbs host/VM clock skew)
publish-due <post_id>          a scheduled post's slot time has come
short-link <post_id> <platform> the post's first short URL for the platform (exit 1 if none)
invite-link <email>            the token of a new link for the address's invite (the emailed one is
                               stored only as a hash and stops working; exit 1 if not invited)"""

import argparse
import asyncio
import uuid
from typing import get_args

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.security import hash_token, new_session_token
from app.domain.strategy import Platform
from tests.e2e import guard

SQL = {
    "digest-due": "UPDATE brands SET digest_due_at = now() - interval '1 hour' WHERE id = :id",
    "publish-due": "UPDATE posts SET publish_at = now() WHERE id = :id AND status = 'scheduled'",
    "short-link": "SELECT short_url FROM short_links WHERE post_id = :id AND platform = :platform"
    " ORDER BY created_at, id LIMIT 1",
    "invite-link": "UPDATE invites SET token_hash = :hash WHERE email = :email",
}


async def run(database_url: str, args: argparse.Namespace) -> str | None:
    engine = create_async_engine(database_url, hide_parameters=True)
    try:
        async with engine.begin() as conn:
            if args.command == "short-link":
                params = {"id": args.id, "platform": args.platform}
                value: str | None = await conn.scalar(text(SQL["short-link"]), params)
                return value
            if args.command == "invite-link":
                token = new_session_token()
                invited = await conn.execute(
                    text(SQL["invite-link"]), {"hash": hash_token(token), "email": args.email}
                )
                return token if invited.rowcount else None
            result = await conn.execute(text(SQL[args.command]), {"id": args.id})
            return str(result.rowcount)
    finally:
        await engine.dispose()


def main() -> None:
    settings = guard()
    parser = argparse.ArgumentParser(prog="python -m tests.e2e.ctl")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("digest-due").add_argument("id", type=uuid.UUID)
    commands.add_parser("publish-due").add_argument("id", type=uuid.UUID)
    short = commands.add_parser("short-link")
    short.add_argument("id", type=uuid.UUID)
    short.add_argument("platform", choices=get_args(Platform))
    commands.add_parser("invite-link").add_argument("email")
    args = parser.parse_args()
    out = asyncio.run(run(settings.database_url, args))
    if out is None:
        raise SystemExit(1)
    print(out)


if __name__ == "__main__":
    main()
