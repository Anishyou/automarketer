"""WhatsApp numbers (FR-N1, FR-G7). A member's own number gets their approvals once they typed the
code that was sent to it: a mistyped number must never let a stranger approve posts."""

import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.security import hash_token
from app.domain.accounts import Membership
from app.domain.approvals import ApprovalLink
from app.providers.messenger.base import Message, Messenger, MessengerError
from app.services import audit, rate_limit

log = structlog.get_logger()

CODE_LIFETIME = timedelta(minutes=10)
MAX_TRIES = 5
CODES_PER_DAY = 5  # per member and workspace
MESSAGES_PER_DAY = 5  # to one number, whoever asks
REQUESTS_PER_DAY = 20  # photo requests per workspace


def available(messenger: Messenger | None) -> Messenger:
    if messenger is None:
        raise AppError("whatsapp_unavailable", 409, "WhatsApp isn't set up here.")
    return messenger


async def charge(db: AsyncSession, phone: str, key: str, limit: int) -> None:
    """One message to `phone` counted against `key`'s daily limit and the number's own, so nobody
    can use us to flood one. Commits, so a message that fails counts too."""
    # Both, then commit: a refusal leaves neither counted.
    taken = await rate_limit.take_daily(db, f"whatsapp:{key}", limit)
    taken = taken and await rate_limit.take_daily(
        db, f"whatsapp:to:{hash_token(phone)}", MESSAGES_PER_DAY
    )
    if not taken:
        await db.rollback()
        raise AppError("rate_limited", 429, "Too many WhatsApp messages today. Try tomorrow.")
    await db.commit()


async def deliver(messenger: Messenger, message: Message) -> None:
    try:
        await messenger.send(message)
    except MessengerError as exc:
        log.warning("whatsapp_send_failed", template=message.template, error=str(exc))
        raise AppError(
            "message_failed", 502, "We couldn't send the WhatsApp message. Try again."
        ) from None


async def read(db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID) -> Membership:
    return await _member(db, workspace_id, user_id, lock=False)


async def start(
    db: AsyncSession,
    messenger: Messenger | None,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    phone: str,
) -> Membership:
    """Sends a code to the number; a connected one stays until the new one is confirmed."""
    ready = available(messenger)
    member_id = (await _member(db, workspace_id, user_id, lock=False)).id
    await charge(db, phone, f"codes:{member_id}", CODES_PER_DAY)
    code = f"{secrets.randbelow(10**6):06d}"
    # The button copies the code.
    await deliver(ready, Message(to=phone, template="code", params=(code,), links=(code,)))
    member = await _member(db, workspace_id, user_id, lock=True)
    member.whatsapp_check = {
        "phone": phone,
        "code_hash": _hash(member, code),
        "expires_at": (datetime.now(UTC) + CODE_LIFETIME).isoformat(),
        "tries": 0,
    }
    await db.commit()
    return member


async def confirm(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, code: str
) -> Membership:
    member = await _member(db, workspace_id, user_id, lock=True)
    check: dict[str, Any] | None = member.whatsapp_check
    if (
        check is None
        or check["tries"] >= MAX_TRIES
        or datetime.now(UTC) >= datetime.fromisoformat(check["expires_at"])
    ):
        raise AppError("code_expired", 409, "This code no longer works. Ask for a new one.")
    if not hmac.compare_digest(_hash(member, code), check["code_hash"]):
        member.whatsapp_check = {**check, "tries": check["tries"] + 1}
        await db.commit()
        raise AppError("wrong_code", 422, "That code isn't right.")
    if member.whatsapp != check["phone"]:
        await _forget_links(db, member)  # the old number can no longer approve
    member.whatsapp, member.whatsapp_check = check["phone"], None
    audit.record(db, workspace_id, "whatsapp.connected", user_id)
    await db.commit()
    return member


async def disconnect(db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    await forget(db, await _member(db, workspace_id, user_id, lock=True), user_id)
    await db.commit()


async def forget(db: AsyncSession, member: Membership, actor_id: uuid.UUID) -> None:
    """Removes the locked member's number; also when they may no longer approve, because then they
    can't disconnect it themselves. The caller commits."""
    if member.whatsapp is not None:
        await _forget_links(db, member)
        audit.record(db, member.workspace_id, "whatsapp.disconnected", actor_id)
    member.whatsapp = member.whatsapp_check = None


async def _forget_links(db: AsyncSession, member: Membership) -> None:
    """The links in the messages the number already has stop working."""
    await db.execute(
        delete(ApprovalLink).where(
            ApprovalLink.workspace_id == member.workspace_id,
            ApprovalLink.user_id == member.user_id,
            ApprovalLink.channel == "whatsapp",
        )
    )


async def _member(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, *, lock: bool
) -> Membership:
    query = select(Membership).where(
        Membership.workspace_id == workspace_id, Membership.user_id == user_id
    )
    if lock:
        query = query.with_for_update()
    found = await db.scalar(query.execution_options(populate_existing=True))
    if found is None:  # removed after authorize
        raise AppError("workspace_not_found", 404, "Workspace not found")
    return found


def _hash(member: Membership, code: str) -> str:
    return hash_token(f"{member.id}:{code}")
