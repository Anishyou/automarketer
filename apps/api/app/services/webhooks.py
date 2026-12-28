"""Webhooks (FR-G6): add, remove and test an address, queue one `webhook_delivery` job per address
for a post's event inside the transaction that caused it, and send it signed. An address can itself
be a secret (Zapier's are), so only its host is logged or audited."""

import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from uuid_utils.compat import uuid7

from app.core.errors import AppError
from app.core.safe_http import FetchError, SafeHttpClient
from app.core.security import SecretBox, SecretUnreadable, new_webhook_secret
from app.domain.accounts import Workspace
from app.domain.calendar import CalendarSlot
from app.domain.posts import Post, PostVariant
from app.domain.webhooks import OFF_AFTER, Webhook, WebhookEvent, secret_aad
from app.services import audit, rate_limit
from app.workers.queue import JobContext, JobQueue

log = structlog.get_logger()

MAX_WEBHOOKS = 10  # per workspace; each event makes a job for every one
TIMEOUT = 5.0  # seconds for one request: a worker runs one job at a time
TEST_LIMIT = 10  # tests of one webhook a minute
MAX_ATTEMPTS = 12  # backoff 10 s doubling up to an hour: the last one over 3 hours after the first


# What trying again can't change.
NEVER = {"invalid_url", "blocked_scheme", "blocked_address"}


def _host(url: str) -> str:
    return urlsplit(url).hostname or ""


async def create(
    db: AsyncSession,
    box: SecretBox,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    url: str,
    events: list[WebhookEvent],
) -> tuple[Webhook, str]:
    """The stored webhook and its signing secret, which nothing can show again."""
    # The workspace row's lock makes concurrent creates count one after the other.
    await db.execute(
        select(Workspace.id).where(Workspace.id == workspace_id).with_for_update(key_share=True)
    )
    urls = list(await db.scalars(select(Webhook.url).where(Webhook.workspace_id == workspace_id)))
    if url in urls:
        raise AppError("webhook_exists", 409, "This address is already in the list.")
    if len(urls) >= MAX_WEBHOOKS:
        raise AppError(
            "too_many_webhooks",
            409,
            f"A workspace can have {MAX_WEBHOOKS} webhooks. Remove one you don't use first.",
        )
    secret, webhook_id = new_webhook_secret(), uuid7()
    hook = Webhook(
        id=webhook_id,
        workspace_id=workspace_id,
        url=url,
        events=events,
        secret=box.encrypt(secret, secret_aad(webhook_id)),
    )
    db.add(hook)
    audit.record(
        db, workspace_id, "webhook.created", user_id, host=_host(url), events=", ".join(events)
    )
    await db.commit()
    log.info("webhook_created", webhook_id=str(webhook_id), host=_host(url))
    return hook, secret


async def list_for_workspace(db: AsyncSession, workspace_id: uuid.UUID) -> list[Webhook]:
    """Oldest first."""
    return list(
        await db.scalars(
            select(Webhook).where(Webhook.workspace_id == workspace_id).order_by(Webhook.id)
        )
    )


async def remove(db: AsyncSession, webhook_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Deliveries still queued for it end as skipped."""
    hook = await db.get(Webhook, webhook_id, with_for_update=True)
    if hook is None:  # removed since the route found it
        return
    audit.record(db, hook.workspace_id, "webhook.removed", user_id, host=_host(hook.url))
    await db.delete(hook)
    await db.commit()
    log.info("webhook_removed", webhook_id=str(webhook_id))


async def enqueue(s: AsyncSession, post_id: uuid.UUID, event: WebhookEvent) -> int:
    """One delivery job per address that wants `event`, in the transaction that changed the post;
    returns how many. Never commits, and a failure here rolls back only its own savepoint, so the
    caller's change still goes through."""
    await s.flush()  # outside the try: a failure of the caller's own write is the caller's
    try:
        async with s.begin_nested():
            post = (
                await s.execute(
                    select(
                        Post.workspace_id,
                        Post.brand_id,
                        Post.status,
                        Post.failure_reason,
                        CalendarSlot.starts_at,
                    )
                    .join(CalendarSlot, CalendarSlot.id == Post.slot_id)
                    .where(Post.id == post_id)
                )
            ).one()
            hooks = list(
                await s.scalars(
                    select(Webhook.id)
                    .where(
                        Webhook.workspace_id == post.workspace_id,
                        Webhook.events.contains([event]),
                        Webhook.failures < OFF_AFTER,
                    )
                    .order_by(Webhook.id)
                )
            )
            if not hooks:
                return 0
            platforms = await s.scalars(
                select(PostVariant.platform)
                .where(PostVariant.post_id == post_id)
                .order_by(PostVariant.platform)
            )
            data = {
                "post_id": str(post_id),
                "brand_id": str(post.brand_id),
                "status": post.status,
                "platforms": list(platforms),
                "starts_at": post.starts_at.isoformat(),
                "failure_reason": post.failure_reason if event == "post.failed" else None,
            }
            occurred_at = datetime.now(UTC).isoformat()
            for webhook_id in hooks:
                await JobQueue.enqueue(
                    s,
                    workspace_id=post.workspace_id,
                    type="webhook_delivery",
                    payload={
                        "webhook_id": str(webhook_id),
                        "event": event,
                        "occurred_at": occurred_at,
                        "data": data,
                    },
                    max_attempts=MAX_ATTEMPTS,
                )
            return len(hooks)
    except Exception as exc:
        log.warning(
            "webhook_enqueue_failed",
            post_id=str(post_id),
            webhook_event=event,
            error=type(exc).__name__,
        )
        return 0


def signature(secret: str, timestamp: int, body: bytes) -> str:
    """`t=<unix seconds>,v1=<hex HMAC-SHA256 of "<t>.<body>">`: the time is signed too, so the
    receiver can refuse an old request someone sends again."""
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return f"t={timestamp},v1={mac.hexdigest()}"


async def _send(
    client: SafeHttpClient, url: str, secret: str, delivery_id: uuid.UUID, body: dict[str, Any]
) -> int | None:
    """The answer's status, or None without one. Its body is never read."""
    raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
    headers = {
        "Content-Type": "application/json",
        "X-AutoMarketer-Event": body["type"],
        "X-AutoMarketer-Delivery": str(delivery_id),
        "X-AutoMarketer-Signature": signature(secret, int(time.time()), raw),
    }
    try:
        return (await client.post(url, json=raw, headers=headers, read_body=False)).status
    except FetchError as exc:
        log.info("webhook_no_answer", webhook_host=_host(url), code=exc.code)
        if exc.code in NEVER:
            raise
        return None


async def _attempt(
    db: AsyncSession,
    client: SafeHttpClient,
    box: SecretBox,
    hook: Webhook,
    delivery_id: uuid.UUID,
    event: str,
    occurred_at: str,
    data: dict[str, Any],
) -> int | None:
    """Sends once, without holding a transaction meanwhile, and keeps the result on the webhook."""
    webhook_id, url = hook.id, hook.url
    body = {
        "id": str(delivery_id),
        "type": event,
        "occurred_at": occurred_at,
        "workspace_id": str(hook.workspace_id),
        "data": data,
    }
    try:
        secret = box.decrypt(hook.secret, secret_aad(webhook_id))
    except SecretUnreadable:
        raise AppError(
            "webhook_secret_unreadable", 409, "Remove this webhook and add it again."
        ) from None
    await db.commit()
    refused: FetchError | None = None
    status = None
    try:
        status = await _send(client, url, secret, delivery_id, body)
    except FetchError as exc:
        refused = exc
    await db.execute(
        update(Webhook)
        .where(Webhook.id == webhook_id)
        .values(
            last_delivery_at=func.now(),
            last_status=status,
            failures=0 if delivered(status) else Webhook.failures + 1,
        )
    )
    await db.commit()
    if refused is not None:
        raise refused
    return status


def delivered(status: int | None) -> bool:
    return status is not None and 200 <= status < 300


async def test(
    db: AsyncSession, client: SafeHttpClient, box: SecretBox, webhook_id: uuid.UUID
) -> int | None:
    """Sends a `webhook.test` now, once; the answer's status or None. One that gets through also
    switches a webhook on again."""
    count, retry_after = await rate_limit.hit(db, f"webhook_test:{webhook_id}", 60)
    if count > TEST_LIMIT:
        raise rate_limit.too_many(retry_after)
    hook = await db.get(Webhook, webhook_id)
    if hook is None:
        raise AppError("webhook_not_found", 404, "Webhook not found")
    at = datetime.now(UTC).isoformat()
    try:
        return await _attempt(db, client, box, hook, uuid7(), "webhook.test", at, {})
    except FetchError:
        return None


async def deliver(
    engine: AsyncEngine,
    client: SafeHttpClient,
    box: SecretBox,
    ctx: JobContext,
    webhook_id: uuid.UUID,
    event: WebhookEvent,
    occurred_at: str,
    data: dict[str, Any],
) -> dict[str, Any]:
    """The `webhook_delivery` job. Every attempt has the job's id as its delivery id, so a receiver
    can ignore a repeat; anything but a 2xx makes the queue try again, unless that can't help."""
    async with AsyncSession(engine) as db:
        hook = await db.scalar(
            select(Webhook).where(
                Webhook.id == webhook_id, Webhook.workspace_id == ctx.workspace_id
            )
        )
        if hook is None or hook.off:
            return {"outcome": "skipped"}
        try:
            status = await _attempt(db, client, box, hook, ctx.job_id, event, occurred_at, data)
        except AppError as exc:  # its secret can't be read, or its address may not be called
            return {"outcome": "failed", "code": exc.code}
    if not delivered(status):
        answer = "nothing" if status is None else str(status)
        raise AppError("webhook_failed", 502, f"The webhook's address answered {answer}")
    return {"outcome": "delivered", "status": status}
