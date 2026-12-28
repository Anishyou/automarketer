"""Request dependencies: the signed-in session and user (with the per-user request limit), workspace
authorization and the per-IP auth limit."""

import re
import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.permissions import Permission, allows
from app.core.security import hash_token
from app.db.base import Base
from app.db.session import get_db
from app.domain.accounts import Membership, User, UserSession
from app.services import rate_limit, workspaces

SESSION_COOKIE = "am_session"
AUTH_IP_LIMIT = 20
AUTH_IP_WINDOW_SECONDS = 60
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

Db = Annotated[AsyncSession, Depends(get_db)]
session_cookie = APIKeyCookie(name=SESSION_COOKIE, auto_error=False)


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
    # again gives no fresh allowance. API keys (FR-A4) take a bucket each, by key id.
    await rate_limit.limit_requests(db, f"user:{session.user_id}")
    return session


async def current_user(session: Annotated[UserSession, Depends(current_session)]) -> User:
    return session.user


def authorize(
    read: Permission, write: Permission, *, resource: type[Base] | None = None
) -> Callable[..., Awaitable[Membership]]:
    """Router-level dependency: the user's membership in the {workspace_id} workspace, with `read`
    required for safe methods and `write` for the rest (FR-A3, NFR-S1). With `resource`, a
    WorkspaceScoped model such as Job, the workspace is the one that owns the {job_id} row; a
    multi-word model takes a snake_case parameter (CalendarSlot: {calendar_slot_id})."""
    name = resource.__name__ if resource else "Workspace"
    snake = re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()  # CalendarSlot -> calendar_slot
    param = f"{snake}_id"

    async def dependency(
        request: Request, db: Db, user: Annotated[User, Depends(current_user)]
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
        membership = await workspaces.membership(db, workspace_id, user.id)
        if membership is None:
            raise not_found
        permission = read if request.method in SAFE_METHODS else write
        if not allows(membership.role, permission):
            raise AppError("forbidden", 403, "You don't have permission to do that.")
        return membership

    return dependency


async def auth_ip_limit(request: Request, db: Db) -> None:
    # client is None only off a TCP socket (e.g. a unix socket); those share one bucket.
    host = request.client.host if request.client else "unknown"
    count, retry_after = await rate_limit.hit(db, "auth_ip:" + host, AUTH_IP_WINDOW_SECONDS)
    if count > AUTH_IP_LIMIT:
        raise rate_limit.too_many(retry_after)
