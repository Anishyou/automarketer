"""`python -m app.services.approval.preview` prints the HTML of a sample digest, without a
database. `--links <post_id> --user <email>` (PROVIDERS=fake only) creates or reuses an approval
link for that post and member and prints its Approve and Skip URLs, so the landing states can be
reached by hand."""

import argparse
import asyncio
import sys
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.permissions import MATRIX, Permission
from app.core.settings import ConfigError, get_settings
from app.domain.accounts import Membership, User
from app.domain.approvals import ApprovalLink
from app.domain.posts import Post
from app.services.approval.digest import Card, Digest, render
from app.services.approval.links import LIFETIME, shown_of, url


def sample() -> Digest:
    web = get_settings().public_web_url
    until = datetime.now(UTC) + timedelta(days=7)
    cards = [
        Card(
            brand=brand,
            text=text,
            hashtags=tags,
            goes_out=goes_out,
            where=where,
            photo_url=None,
            photo_alt="",
            approve_url=f"{web}/a/sample-{i}-approve",
            skip_url=f"{web}/a/sample-{i}-skip",
        )
        for i, (brand, text, tags, goes_out, where) in enumerate(
            [
                (
                    "Nori Kitchen",
                    "Tonkotsu ramen, 18 hours in the pot. Friday's first bowls go at 6.",
                    ["ramen", "tonkotsu"],
                    "Fri 23 Oct, 18:00",
                    "Instagram, Facebook",
                ),
                (
                    "Nori Kitchen",
                    "Salmon nigiri, cut to order at the counter. Book the 7pm sitting.",
                    ["sushi"],
                    "Sat 24 Oct, 12:00",
                    "Instagram",
                ),
                (
                    "Pulse Studio",
                    "Friday night: two rooms, one queue. Doors at 9.",
                    [],
                    "Fri 23 Oct, 21:00",
                    "Instagram",
                ),
            ]
        )
    ]
    return Digest(
        to="maya@example.com",
        total=len(cards),
        blocked=0,
        cards=cards,
        brands=["Nori Kitchen", "Pulse Studio"],
        going_out=["Nori Kitchen", "Pulse Studio"],
        first_day="Fri 23 Oct",
        cadence="weekly",
        send_day="Monday",
        send_time="08:00",
        until=f"{until:%a} {until.day} {until:%b}",
        web=web,
    )


async def dev_links(post_id: uuid.UUID, email: str) -> list[str]:
    """An unused, unexpired link for the post's current version and the member, else a new one."""
    engine = create_async_engine(get_settings().database_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            post = await db.get(Post, post_id)
            user = await db.scalar(select(User).where(User.email == email.strip().lower()))
            if post is None or user is None:
                raise SystemExit("No such post or user.")
            role = await db.scalar(
                select(Membership.role).where(
                    Membership.workspace_id == post.workspace_id, Membership.user_id == user.id
                )
            )
            if role is None or role not in MATRIX[Permission.edit]:
                raise SystemExit("That user can't approve posts in the post's workspace.")
            link = await db.scalar(
                select(ApprovalLink)
                .where(
                    ApprovalLink.post_id == post.id,
                    ApprovalLink.user_id == user.id,
                    ApprovalLink.job_id.is_(None),
                    ApprovalLink.post_version == post.version,
                    ApprovalLink.used_at.is_(None),
                    ApprovalLink.expires_at > datetime.now(UTC),
                )
                .order_by(ApprovalLink.id.desc())
                .limit(1)
            )
            if link is None:
                link = ApprovalLink(
                    workspace_id=post.workspace_id,
                    post_id=post.id,
                    user_id=user.id,
                    post_version=post.version,
                    shown=shown_of(post),
                    total=1,
                    blocked=0,
                    expires_at=datetime.now(UTC) + LIFETIME,
                    sent_at=datetime.now(UTC),
                )
                db.add(link)
                await db.commit()
            return [f"Approve: {url(link, 'approve')}", f"Skip: {url(link, 'skip')}"]
    finally:
        await engine.dispose()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.services.approval.preview")
    parser.add_argument("--links", type=uuid.UUID, metavar="POST_ID")
    parser.add_argument("--user", metavar="EMAIL")
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.links is None:
        print(render(sample()).html)
        return 0
    if settings.providers != "fake" or not args.user:
        print("--links needs --user and runs only with PROVIDERS=fake.", file=sys.stderr)
        return 2
    print("\n".join(asyncio.run(dev_links(args.links, args.user))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
