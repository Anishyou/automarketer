"""The publish notice email (FR-H4): the `publish_notice` job's send, one email to one member
about a post whose round ended `failed` or `exported` (enqueued by `notices`)."""

import uuid
from typing import Any, Literal

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.permissions import MATRIX, Permission
from app.core.settings import get_settings
from app.domain.accounts import Membership, User
from app.domain.brands import Brand
from app.domain.calendar import CalendarSlot
from app.domain.posts import Post
from app.providers.email.base import Email, EmailProvider
from app.services import brand_profile
from app.services.approval.digest import TEMPLATES, _when
from app.services.approval.links import brand_name
from app.services.strategy.calendar import zone
from app.workers.queue import JobContext

log = structlog.get_logger()

REASON_MAX = 500
SKIPPED = {"outcome": "skipped"}
COPY = {
    "failed": (
        "A post couldn't be published",
        "{brand}'s post for {when} hit a problem.",
        "Open the post to see what happened",
    ),
    "exported": (
        "A post is ready to post by hand",
        "{brand}'s post for {when} has an export ready: its media and caption, to post by hand.",
        "Download it from the post",
    ),
}


def render(
    kind: Literal["failed", "exported"],
    *,
    brand: str,
    when: str,
    url: str,
    to: str,
    failure_reason: str | None,
) -> Email:
    """The email: an HTML part and a plain-text part with the same copy and link. The subject
    holds no user or third-party text."""
    subject, line, action = COPY[kind]
    reason = " ".join((failure_reason or "").split())
    if len(reason) > REASON_MAX:
        reason = reason[: REASON_MAX - 1] + "…"
    values = {
        "subject": subject,
        "line": line.format(brand=brand, when=when),
        "reason": reason,
        "action": action,
        "url": url,
        "brand": brand,
        "to": to,
    }
    return Email(
        to=to,
        subject=subject,
        text=TEMPLATES.get_template("publish_notice.txt").render(values),
        html=TEMPLATES.get_template("publish_notice.html").render(values),
    )


async def send(
    engine: AsyncEngine,
    email: EmailProvider,
    *,
    ctx: JobContext,
    post_id: uuid.UUID,
    user_id: uuid.UUID,
    round: int,  # noqa: A002
    kind: str,
) -> dict[str, Any]:
    """The `publish_notice` job: skipped once the post moved on (gone, another status or round)
    or the user may no longer approve; an `EmailError` propagates so the queue retries."""
    fields = {"post_id": str(post_id), "user_id": str(user_id), "kind": kind}
    async with AsyncSession(engine) as db:
        post = (
            await db.execute(
                select(
                    Post.status,
                    Post.publish_round,
                    Post.failure_reason,
                    Post.brand_id,
                    CalendarSlot.starts_at,
                    Brand.timezone,
                )
                .join(CalendarSlot, CalendarSlot.id == Post.slot_id)
                .join(Brand, Brand.id == Post.brand_id)
                .where(Post.id == post_id, Post.workspace_id == ctx.workspace_id)
            )
        ).one_or_none()
        roles = [r.value for r in MATRIX[Permission.edit]]
        address = await db.scalar(
            select(User.email)
            .join(Membership, Membership.user_id == User.id)
            .where(
                User.id == user_id,
                Membership.workspace_id == ctx.workspace_id,
                Membership.role.in_(roles),
            )
        )
        if post is None or post.status != kind or post.publish_round != round or address is None:
            log.info("publish_notice_skipped", **fields)
            return SKIPPED
        name = brand_name(await brand_profile._current(db, ctx.workspace_id, post.brand_id))
    message = render(
        "failed" if kind == "failed" else "exported",
        brand=name,
        when=_when(post.starts_at.astimezone(zone(post.timezone))),
        url=f"{get_settings().public_web_url}/posts/{post_id}",
        to=address,
        failure_reason=post.failure_reason,
    )
    await email.send(message)
    log.info("publish_notice_sent", **fields)
    return {"outcome": "sent", "kind": kind}
