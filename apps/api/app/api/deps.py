"""Request dependencies: the signed-in session and user, and the per-IP auth limit."""

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.security import hash_token
from app.db.session import get_db
from app.domain.accounts import User, UserSession
from app.services import rate_limit

SESSION_COOKIE = "am_session"
AUTH_IP_LIMIT = 20
AUTH_IP_WINDOW_SECONDS = 60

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
    return session


async def current_user(session: Annotated[UserSession, Depends(current_session)]) -> User:
    return session.user


async def auth_ip_limit(request: Request, db: Db) -> None:
    # client is None only off a TCP socket (e.g. a unix socket); those share one bucket.
    host = request.client.host if request.client else "unknown"
    count, retry_after = await rate_limit.hit(db, "auth_ip:" + host, AUTH_IP_WINDOW_SECONDS)
    if count > AUTH_IP_LIMIT:
        raise rate_limit.too_many(retry_after)
