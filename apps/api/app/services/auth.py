"""Signup, login and the current user's memberships (FR-A1, FR-A2)."""

import uuid
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.security import hash_password, hash_token, new_session_token, verify_password
from app.domain.accounts import Membership, Role, User, UserSession, Workspace
from app.services import audit, rate_limit, workspaces

log = structlog.get_logger()

SESSION_TTL = timedelta(days=14)
LOGIN_LIMIT = 5
LOGIN_WINDOW_SECONDS = 15 * 60
# Verified when there is no hash to check, so a missing account costs the same time.
_DUMMY_HASH = hash_password("not a real password")


def _new_session(db: AsyncSession, user: User) -> str:
    token = new_session_token()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=datetime.now(UTC) + SESSION_TTL,
        )
    )
    return token


def add_owner(db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """The owner membership of a new workspace (signup, the demo seed); no flush or commit."""
    db.add(Membership(workspace_id=workspace_id, user_id=user_id, role=Role.owner))


async def signup(db: AsyncSession, email: str, password: str) -> tuple[User, str]:
    """Creates a workspace, its owner and a session; returns the user and the raw token."""
    workspace = Workspace(name="My workspace")
    user = User(email=email, password_hash=hash_password(password))
    db.add_all([workspace, user])
    try:
        await db.flush()
    except IntegrityError:
        # Also catches a concurrent signup that lost the race on uq_users_email.
        await db.rollback()
        raise AppError("email_taken", 409, "There's already an account with this email.") from None
    add_owner(db, workspace.id, user.id)
    token = _new_session(db, user)
    await db.commit()
    log.info("signup_succeeded", user_id=str(user.id))
    return user, token


async def check_password(db: AsyncSession, email: str, password: str) -> User:
    """The account the two match, else 401; 429 after LOGIN_LIMIT failures. Commits the count."""
    key = "login:" + email
    count, retry_after = await rate_limit.hit(db, key, LOGIN_WINDOW_SECONDS)
    if count > LOGIN_LIMIT:
        log.info("login_rate_limited")
        raise rate_limit.too_many(retry_after)
    user = await db.scalar(select(User).where(User.email == email))
    stored = user.password_hash if user is not None else None
    valid = verify_password(stored or _DUMMY_HASH, password)
    if user is None or stored is None or not valid:
        log.info("login_failed")
        if count == LOGIN_LIMIT:
            log.info("login_rate_limited")
            raise rate_limit.too_many(retry_after)
        raise AppError("invalid_credentials", 401, "That email and password don't match")
    await rate_limit.clear(db, key)
    return user


async def start_session(db: AsyncSession, user: User) -> str:
    """The raw token of a new session, with a login event in each of the user's workspaces; no
    commit."""
    for workspace_id, *_ in await memberships(db, user.id):
        audit.record(db, workspace_id, "login", user.id)
    return _new_session(db, user)


async def login(db: AsyncSession, email: str, password: str) -> tuple[User, str]:
    user = await check_password(db, email, password)
    token = await start_session(db, user)
    await db.commit()
    log.info("login_succeeded", user_id=str(user.id))
    return user, token


async def logout(db: AsyncSession, session: UserSession) -> None:
    session.revoked_at = datetime.now(UTC)
    await db.commit()


async def memberships(
    db: AsyncSession, user_id: uuid.UUID
) -> list[tuple[uuid.UUID, str, Role, datetime | None]]:
    """(workspace_id, workspace_name, role, delete_after) per membership, oldest first. A workspace
    being deleted is listed only for its owner (FR-L5)."""
    result = await db.execute(
        select(Membership.workspace_id, Workspace.name, Membership.role, Workspace.delete_after)
        .join(Workspace, Workspace.id == Membership.workspace_id)
        .where(Membership.user_id == user_id, workspaces.open_to())
        .order_by(Membership.created_at, Membership.id)
    )
    return list(result.all())
