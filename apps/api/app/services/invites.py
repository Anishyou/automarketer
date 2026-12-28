"""Member invites (FR-A5): one open invite per email and workspace, sent as a link whose token is
stored only as its SHA-256. An accepted, declined or cancelled invite's row is deleted; the audit
log keeps what happened."""

import uuid
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.security import hash_password, hash_token, new_session_token
from app.core.settings import get_settings
from app.domain.accounts import Invite, Membership, Role, User, Workspace, not_deleting
from app.providers.email.base import Email, EmailError, EmailProvider
from app.services import audit, auth, rate_limit

log = structlog.get_logger()

LIFETIME = timedelta(days=7)
DAILY_LIMIT = 50  # invite emails per workspace and UTC day: the address is anybody's
MAX_TOKEN_LENGTH = 100


async def create(
    db: AsyncSession,
    email_provider: EmailProvider,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    email: str,
    role: Role,
) -> Invite:
    """Emails the link before the commit, so a failed send leaves nothing behind. Inviting an
    address again replaces its invite: the earlier link stops working."""
    # Two invites for one address come one after the other. FOR NO KEY UPDATE, because the lock is
    # held while the email is sent: FOR UPDATE would block every insert of a row of the workspace.
    workspace = await db.scalar(
        select(Workspace).where(Workspace.id == workspace_id).with_for_update(key_share=True)
    )
    inviter = await db.get(User, user_id)
    assert workspace is not None and inviter is not None  # authorize() found both
    member = await db.scalar(
        select(Membership.id)
        .join(User, User.id == Membership.user_id)
        .where(Membership.workspace_id == workspace_id, User.email == email)
    )
    if member is not None:
        raise AppError("already_member", 409, f"{email} is already in this workspace.")
    if not await rate_limit.take_daily(db, f"invites:{workspace_id}", DAILY_LIMIT):
        raise AppError(
            "too_many_invites", 429, "You've sent a lot of invites today. Try again tomorrow."
        )
    await db.execute(
        delete(Invite).where(Invite.workspace_id == workspace_id, Invite.email == email)
    )
    token = new_session_token()
    invite = Invite(
        workspace_id=workspace_id,
        email=email,
        role=role,
        invited_by=user_id,
        token_hash=hash_token(token),
        expires_at=datetime.now(UTC) + LIFETIME,
    )
    db.add(invite)
    audit.record(db, workspace_id, "member.invited", user_id, member=email, role=role.value)
    until = invite.expires_at
    article = "an" if role.value[0] in "aeiou" else "a"
    text = (
        f"{inviter.email} invited you to join {workspace.name} on AutoMarketer as {article}"
        f" {role.value}.\n\nJoin here: {get_settings().public_web_url}/invite/{token}\n\n"
        f"This link works until {until.day} {until:%b}. If you didn't expect it, ignore this"
        " email.\n"
    )
    try:
        # The workspace's name stays out of the subject: it is free text.
        await email_provider.send(
            Email(to=email, subject="You're invited to AutoMarketer", text=text)
        )
    except EmailError:
        raise AppError("email_failed", 502, "We couldn't send the email. Try again.") from None
    await db.commit()
    log.info("invite_created", invite_id=str(invite.id), user_id=str(user_id))
    return invite


async def change_role(
    db: AsyncSession, invite_id: uuid.UUID, actor_id: uuid.UUID, role: Role
) -> Invite:
    invite = await _lock(db, invite_id)
    if invite.role != role:
        audit.record(
            db,
            invite.workspace_id,
            "invite.role_changed",
            actor_id,
            member=invite.email,
            role=role.value,
            previous=invite.role.value,
        )
        invite.role = role
    await db.commit()
    return invite


async def cancel(db: AsyncSession, invite_id: uuid.UUID, actor_id: uuid.UUID) -> None:
    invite = await _lock(db, invite_id)
    audit.record(db, invite.workspace_id, "invite.cancelled", actor_id, member=invite.email)
    await db.delete(invite)
    await db.commit()


async def _lock(db: AsyncSession, invite_id: uuid.UUID) -> Invite:
    invite = await db.scalar(
        select(Invite)
        .where(Invite.id == invite_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if invite is None:  # accepted or cancelled after authorize
        raise AppError("invite_not_found", 404, "Invite not found")
    return invite


async def read(db: AsyncSession, token: str) -> tuple[Invite, str, str | None, bool]:
    """The open invite, its workspace's name, the inviter's email, and whether the invited address
    already has an account to sign in to."""
    invite = await _open(db, token)
    workspace = await db.get(Workspace, invite.workspace_id)
    inviter = await db.get(User, invite.invited_by) if invite.invited_by else None
    user = await _user(db, invite.email)
    assert workspace is not None  # the invite's foreign key
    return (
        invite,
        workspace.name,
        inviter.email if inviter else None,
        user is not None and user.password_hash is not None,
    )


async def accept(db: AsyncSession, token: str, password: str) -> tuple[User, str]:
    """Joins the workspace and signs in; returns the user and the raw session token. The link proves
    the address: a new account is created with `password`, and an existing one must match it."""
    invite = await _open(db, token)
    user = await _user(db, invite.email)
    if user is None:
        user = User(email=invite.email, password_hash=hash_password(password))
        db.add(user)
        try:
            await db.flush()
        except IntegrityError:  # signed up a moment ago
            await db.rollback()
            raise AppError(
                "email_taken", 409, "There's already an account with this email. Try again."
            ) from None
    elif user.password_hash is None:
        user.password_hash = hash_password(password)
    else:
        user = await auth.check_password(db, invite.email, password)
    # Deleted only now, because the password check commits; the row's lock lets one accept win.
    role = await db.scalar(delete(Invite).where(Invite.id == invite.id).returning(Invite.role))
    if role is None:
        await db.rollback()
        raise _not_found()
    joined = await db.scalar(
        insert(Membership)
        .values(workspace_id=invite.workspace_id, user_id=user.id, role=role)
        .on_conflict_do_nothing()
        .returning(Membership.id)
    )
    if joined is not None:
        audit.record(
            db,
            invite.workspace_id,
            "member.joined",
            user.id,
            member=invite.email,
            role=role.value,
        )
    session = await auth.start_session(db, user)
    await db.commit()
    log.info("invite_accepted", invite_id=str(invite.id), user_id=str(user.id))
    return user, session


async def decline(db: AsyncSession, token: str) -> None:
    invite = await _open(db, token)
    gone = await db.scalar(delete(Invite).where(Invite.id == invite.id).returning(Invite.id))
    if gone is not None:
        audit.record(db, invite.workspace_id, "invite.declined", None, member=invite.email)
    await db.commit()


async def _open(db: AsyncSession, token: str) -> Invite:
    """The usable invite for the token, else 404 or 410."""
    invite = None
    if len(token) <= MAX_TOKEN_LENGTH:
        invite = await db.scalar(
            select(Invite).where(
                Invite.token_hash == hash_token(token), not_deleting(Invite.workspace_id)
            )
        )
    if invite is None:
        raise _not_found()
    if datetime.now(UTC) >= invite.expires_at:
        raise AppError("invite_expired", 410, "This invite has expired.")
    return invite


def _not_found() -> AppError:
    return AppError("invite_not_found", 404, "This link doesn't work.")


async def _user(db: AsyncSession, email: str) -> User | None:
    user: User | None = await db.scalar(select(User).where(User.email == email))
    return user
