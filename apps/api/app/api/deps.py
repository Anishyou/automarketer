"""Request dependencies: the caller (a signed-in session or an API key, each with its request
limit), workspace authorization and the per-IP auth limit."""

import re
import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.permissions import Permission, allows
from app.core.security import hash_token
from app.db.base import Base
from app.db.session import get_db
from app.domain.accounts import ApiKey, Membership, User, UserSession
from app.services import api_keys, audit, rate_limit, workspaces

SESSION_COOKIE = "am_session"
AUTH_IP_LIMIT = 20
AUTH_IP_WINDOW_SECONDS = 60
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

Db = Annotated[AsyncSession, Depends(get_db)]
session_cookie = APIKeyCookie(name=SESSION_COOKIE, auto_error=False)
bearer = HTTPBearer(auto_error=False, description="An API key: `am_live_…` (FR-A4).")


async def current_session(
    db: Db, token: Annotated[str | None, Depends(session_cookie)]
) -> UserSession:
    session = None
    if token:
        session = await db.scalar(
            select(UserSession).where(
                UserSession.token_hash == hash_token(token),
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > func.now(),
            )
        )
    if session is None:
        raise AppError("unauthenticated", 401, "Sign in to continue.")
    # NFR-S7: every signed-in route comes through here. Per user, not per session, so signing in
    # again gives no fresh allowance. API keys take a bucket each (`caller`).
    await rate_limit.limit_requests(db, f"user:{session.user_id}")
    return session


async def current_user(session: Annotated[UserSession, Depends(current_session)]) -> User:
    return session.user


async def caller(
    db: Db,
    token: Annotated[str | None, Depends(session_cookie)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User | ApiKey:
    """An `Authorization: Bearer` header decides alone: a wrong key never falls back to a cookie."""
    db.info[audit.API_KEY] = None
    if credentials is None:
        return (await current_session(db, token)).user
    key = await api_keys.authenticate(db, credentials.credentials)
    if key is None:
        raise AppError("unauthenticated", 401, "This API key isn't valid.")
    await rate_limit.limit_requests(db, f"key:{key.id}")
    db.info[audit.API_KEY] = key.id
    return key


def authorize(
    read: Permission,
    write: Permission,
    *,
    resource: type[Base] | None = None,
    allow_keys: bool = True,
    while_deleting: bool = False,
) -> Callable[..., Awaitable[Membership]]:
    """Router-level dependency: the caller's membership in the {workspace_id} workspace, with `read`
    required for safe methods and `write` for the rest (FR-A3, NFR-S1). An API key (FR-A4) reaches
    only its own workspace, as the member who created it, and needs the permission in its own role
    and in that member's; `allow_keys=False` refuses keys. A workspace being
    deleted (FR-L5) is there only for its owner, signed in, to read; `while_deleting=True` lets them
    write too. With `resource`, a
    WorkspaceScoped model such as Job, the workspace is the one that owns the {job_id} row; a
    multi-word model takes a snake_case parameter (CalendarSlot: {calendar_slot_id})."""
    name = resource.__name__ if resource else "Workspace"
    snake = re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()  # CalendarSlot -> calendar_slot
    param = f"{snake}_id"

    async def dependency(
        request: Request, db: Db, who: Annotated[User | ApiKey, Depends(caller)]
    ) -> Membership:
        # Runs before path validation, so the parameter is still the raw string.
        # Unknown, foreign and malformed ids look the same, so ids can't be probed.
        not_found = AppError(
            f"{snake}_not_found", 404, f"{snake.replace('_', ' ').capitalize()} not found"
        )
        try:
            path_id = uuid.UUID(request.path_params[param])
        except (KeyError, ValueError):
            raise not_found from None
        workspace_id: uuid.UUID | None = path_id
        if resource is not None:
            owner = select(resource.__table__.c.workspace_id).where(resource.id == path_id)
            workspace_id = await db.scalar(owner)
        if workspace_id is None:
            raise not_found
        key = who if isinstance(who, ApiKey) else None
        if key is not None and key.workspace_id != workspace_id:
            raise not_found
        user_id = who.created_by if isinstance(who, ApiKey) else who.id
        found = await workspaces.membership(db, workspace_id, user_id)
        if found is None:
            raise not_found
        membership, deleting = found
        if deleting and key is not None:
            raise not_found
        permission = read if request.method in SAFE_METHODS else write
        roles = [membership.role] if key is None else [membership.role, key.role]
        if (key is not None and not allow_keys) or not all(allows(r, permission) for r in roles):
            raise AppError("forbidden", 403, "You don't have permission to do that.")
        if deleting and not while_deleting and request.method not in SAFE_METHODS:
            raise AppError(
                "workspace_deleting",
                409,
                "This workspace is being deleted. Cancel the deletion to change anything.",
            )
        return membership

    return dependency


async def auth_ip_limit(request: Request, db: Db) -> None:
    # client is None only off a TCP socket (e.g. a unix socket); those share one bucket.
    host = request.client.host if request.client else "unknown"
    count, retry_after = await rate_limit.hit(db, "auth_ip:" + host, AUTH_IP_WINDOW_SECONDS)
    if count > AUTH_IP_LIMIT:
        raise rate_limit.too_many(retry_after)
