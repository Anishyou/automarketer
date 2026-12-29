"""Client review links (FR-G5): a brand's posts in review for someone without an account, who can
approve and comment. The token is HMAC-signed from the link's row, so the team can copy it again."""

import base64
import hashlib
import hmac
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import delete, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager

from app.core.errors import AppError
from app.core.permissions import MATRIX, Permission
from app.core.settings import get_settings
from app.domain.accounts import Membership, not_deleting
from app.domain.brands import Brand
from app.domain.calendar import CalendarSlot
from app.domain.client_links import ClientLink, PostComment
from app.domain.posts import Post
from app.providers.storage.base import Storage
from app.services import audit, brand_profile, rate_limit, review
from app.services.approval import links

log = structlog.get_logger()

MAX_LINKS = 20  # per brand
COMMENTS_PER_DAY = 100  # per link
WAITING_MAX = 30  # posts on the page; the next ones show once these are decided
APPROVED_MAX = 10
APPROVED = ("approved", "scheduled")


def now() -> datetime:
    """The current time; tests replace it."""
    return datetime.now(UTC)


def token(link: ClientLink) -> str:
    """ "{link_id.hex}.c.{sig}", signed over the link and its expiry. The "c" keeps it apart from
    an approval email's tokens, which the same key signs."""
    message = f"{link.id.hex}.c.{int(link.expires_at.timestamp())}"
    digest = hmac.new(links._key(), message.encode(), hashlib.sha256).digest()
    return f"{link.id.hex}.c.{base64.urlsafe_b64encode(digest).rstrip(b'=').decode()}"


def url(link: ClientLink) -> str:
    return f"{get_settings().public_web_url}/c/{token(link)}"


MAY_APPROVE = Membership.role.in_([r.value for r in MATRIX[Permission.edit]])


def _maker_may_approve() -> Any:
    """Whoever made the link must still be able to do what it does. `end_all` deletes the links of
    someone who no longer can; this holds even if a row is left."""
    return exists().where(
        Membership.workspace_id == ClientLink.workspace_id,
        Membership.user_id == ClientLink.created_by,
        MAY_APPROVE,
    )


async def list_all(db: AsyncSession, brand_id: uuid.UUID) -> Sequence[ClientLink]:
    found = await db.scalars(
        select(ClientLink).where(ClientLink.brand_id == brand_id).order_by(ClientLink.id.desc())
    )
    return found.all()


async def create(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    user_id: uuid.UUID,
    name: str,
    days: int,
) -> ClientLink:
    # Locked, so a role change or a removal comes before this link or ends it (`end_all`).
    maker = await db.scalar(
        select(Membership.id)
        .where(Membership.workspace_id == workspace_id, Membership.user_id == user_id, MAY_APPROVE)
        .with_for_update(read=True)
    )
    if maker is None:  # changed after authorize
        raise AppError("forbidden", 403, "Your role can't do this.")
    await db.scalar(select(Brand.id).where(Brand.id == brand_id).with_for_update())
    count = await db.scalar(
        select(func.count()).select_from(ClientLink).where(ClientLink.brand_id == brand_id)
    )
    if (count or 0) >= MAX_LINKS:
        raise AppError("too_many_client_links", 409, "Remove a link first.", {"limit": MAX_LINKS})
    link = ClientLink(
        workspace_id=workspace_id,
        brand_id=brand_id,
        created_by=user_id,
        name=name,
        expires_at=(now() + timedelta(days=days)).replace(microsecond=0),
    )
    db.add(link)
    await db.flush()
    audit.record(
        db,
        workspace_id,
        "client_link.created",
        user_id,
        client_link_id=str(link.id),
        brand_id=str(brand_id),
        name=name,
    )
    await db.commit()
    log.info("client_link_created", client_link_id=str(link.id), brand_id=str(brand_id))
    return link


async def remove(db: AsyncSession, link_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """It stops working at once; what the client wrote stays."""
    link = await db.scalar(delete(ClientLink).where(ClientLink.id == link_id).returning(ClientLink))
    if link is not None:
        audit.record(
            db,
            link.workspace_id,
            "client_link.removed",
            user_id,
            client_link_id=str(link_id),
            name=link.name,
        )
    await db.commit()


async def end_all(db: AsyncSession, member: Membership, actor_id: uuid.UUID) -> None:
    """Removes every link the locked member made, for good: they leave or may no longer approve.
    The caller commits."""
    for link in await db.scalars(
        delete(ClientLink)
        .where(
            ClientLink.workspace_id == member.workspace_id, ClientLink.created_by == member.user_id
        )
        .returning(ClientLink)
    ):
        audit.record(
            db,
            member.workspace_id,
            "client_link.removed",
            actor_id,
            client_link_id=str(link.id),
            name=link.name,
        )


async def _open(db: AsyncSession, given: str) -> ClientLink:
    """The link of a token. Every refusal but an expiry is the same 404."""
    parts = given.split(".") if len(given) <= links.MAX_TOKEN_LENGTH else []
    link = None
    if len(parts) == 3 and links.HEX_ID.fullmatch(parts[0]):
        link = await db.scalar(
            select(ClientLink).where(
                ClientLink.id == uuid.UUID(hex=parts[0]),
                _maker_may_approve(),
                not_deleting(ClientLink.workspace_id),
            )
        )
    if link is None or not hmac.compare_digest(given.encode(), token(link).encode()):
        raise AppError("client_link_not_found", 404, "This link doesn't work.")
    if now() >= link.expires_at:
        raise AppError("client_link_expired", 410, "This link has expired.")
    await rate_limit.limit_requests(db, f"client_link:{link.id}")
    return link


async def show(db: AsyncSession, storage: Storage, given: str) -> dict[str, Any]:
    """The page: the posts that wait for an answer, soonest first, then those already approved."""
    link = await _open(db, given)
    link.last_opened_at = now()
    await db.commit()
    brand = await db.get(Brand, link.brand_id)
    assert brand is not None  # the link cascades with it
    profile = await brand_profile._current(db, link.workspace_id, link.brand_id)
    query = (
        select(Post)
        .join(Post.slot)
        .options(contains_eager(Post.slot))
        .where(Post.brand_id == link.brand_id, CalendarSlot.starts_at > now())
        .order_by(CalendarSlot.starts_at, Post.id)
    )
    waiting = await db.scalars(query.where(Post.status == "needs_review").limit(WAITING_MAX))
    posts = list(waiting)
    posts += await db.scalars(query.where(Post.status.in_(APPROVED)).limit(APPROVED_MAX))
    said = await comments(db, [p.id for p in posts])
    return {
        "name": link.name,
        "brand": links.brand_name(profile),
        "timezone": brand.timezone,
        "expires_at": link.expires_at,
        "posts": [await _shown(db, storage, link, post, said.get(post.id, [])) for post in posts],
    }


async def _shown(
    db: AsyncSession, storage: Storage, link: ClientLink, post: Post, said: list[PostComment]
) -> dict[str, Any]:
    view = await links._view(db, storage, post)
    approved = post.status in APPROVED
    return {
        **view["post"],
        "id": post.id,
        "version": post.version,
        "approved": approved,
        # The team fixes a blocked post first; until then the client can only comment.
        "can_approve": not approved and not await review._blocks(db, post),
        # Only their own words: another client's are not theirs to read.
        "comments": [c for c in said if c.client_link_id == link.id],
    }


async def approve(
    db: AsyncSession, storage: Storage, given: str, post_id: uuid.UUID, version: int
) -> dict[str, Any]:
    """Approves the version the page showed, as an approval in the app does."""
    link = await _open(db, given)
    post = await _lock_open(db, link, post_id)
    try:
        await review._approve(db, post, None, version, channel="client", client=link.name)
    except AppError as exc:
        if exc.code != "post_blocked":
            raise
        # Without the flags: what the checks found is for the team.
        raise AppError("post_blocked", 409, "The team has to fix this post first.") from None
    await db.commit()
    log.info("post_approved", post_id=str(post_id), version=post.version, channel="client")
    said = await comments(db, [post_id])
    return await _shown(db, storage, link, post, said.get(post_id, []))


async def comment(
    db: AsyncSession, given: str, post_id: uuid.UUID, version: int, body: str
) -> PostComment:
    link = await _open(db, given)
    post = await _lock_open(db, link, post_id)
    if not await rate_limit.take_daily(db, f"client_comments:{link.id}", COMMENTS_PER_DAY):
        await db.rollback()
        raise AppError("rate_limited", 429, "Too many comments today. Try tomorrow.")
    said = PostComment(
        workspace_id=link.workspace_id,
        post_id=post_id,
        client_link_id=link.id,
        author=link.name,
        body=body,
        post_version=min(version, post.version),
    )
    db.add(said)
    post.auto_approve_at = None  # someone has to read it first
    await db.commit()
    log.info("client_commented", post_id=str(post_id), client_link_id=str(link.id))
    return said


async def _lock_open(db: AsyncSession, link: ClientLink, post_id: uuid.UUID) -> Post:
    """The brand's post, locked, while it waits for an answer."""
    post = await db.scalar(
        select(Post)
        .where(Post.id == post_id, Post.brand_id == link.brand_id)
        .with_for_update(of=Post)
    )
    if post is None:
        raise AppError("post_not_found", 404, "Post not found")
    if post.status != "needs_review" or post.slot.starts_at <= now():
        raise AppError("post_not_open", 409, "This post is no longer waiting for an answer.")
    return post


async def comments(
    db: AsyncSession, post_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[PostComment]]:
    """By post, oldest first."""
    out: dict[uuid.UUID, list[PostComment]] = {}
    if post_ids:
        found = await db.scalars(
            select(PostComment)
            .where(PostComment.post_id.in_(post_ids))
            .order_by(PostComment.post_id, PostComment.id)
        )
        for c in found:
            out.setdefault(c.post_id, []).append(c)
    return out
