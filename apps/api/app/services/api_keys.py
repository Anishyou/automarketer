"""API keys (FR-A4): create (the key is returned once), list, revoke and authenticate."""

import uuid
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import func, select
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.security import API_KEY_PREFIX_LENGTH, hash_token, new_api_key
from app.domain.accounts import ApiKey, Role, User, Workspace
from app.services import audit

log = structlog.get_logger()

MAX_KEYS = 25  # active keys per workspace; each has its own request allowance (NFR-S7)
LAST_USED_STEP = timedelta(minutes=1)  # how stale last_used_at may get, to save a write per call


async def create(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, name: str, role: Role
) -> tuple[ApiKey, str]:
    """The stored key and the key itself, which nothing can show again."""
    # The workspace row's lock makes concurrent creates count one after the other.
    await db.execute(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
    active = await db.scalar(
        select(func.count())
        .select_from(ApiKey)
        .where(ApiKey.workspace_id == workspace_id, ApiKey.revoked_at.is_(None))
    )
    if (active or 0) >= MAX_KEYS:
        raise AppError(
            "too_many_api_keys",
            409,
            f"A workspace can have {MAX_KEYS} API keys. Revoke one you don't use first.",
        )
    secret = new_api_key()
    key = ApiKey(
        workspace_id=workspace_id,
        name=name,
        prefix=secret[:API_KEY_PREFIX_LENGTH],
        key_hash=hash_token(secret),
        role=role,
        created_by=user_id,
    )
    db.add(key)
    audit.record(
        db, workspace_id, "api_key.created", user_id, key=name, prefix=key.prefix, role=role.value
    )
    await db.commit()
    log.info("api_key_created", api_key_id=str(key.id), user_id=str(user_id), role=role.value)
    return key, secret


async def list_active(db: AsyncSession, workspace_id: uuid.UUID) -> list[tuple[ApiKey, str]]:
    """(key, its creator's email), newest first."""
    result = await db.execute(
        select(ApiKey, User.email)
        .join(User, User.id == ApiKey.created_by)
        .where(ApiKey.workspace_id == workspace_id, ApiKey.revoked_at.is_(None))
        .order_by(ApiKey.id.desc())
    )
    return [(key, email) for key, email in result]


async def revoke(db: AsyncSession, api_key_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Stops the key at once; a revoked key stays revoked, so a repeat changes nothing."""
    revoked = (
        await db.execute(
            sql_update(ApiKey)
            .where(ApiKey.id == api_key_id, ApiKey.revoked_at.is_(None))
            .values(revoked_at=func.now())
            .returning(ApiKey.workspace_id, ApiKey.name, ApiKey.prefix)
        )
    ).one_or_none()
    if revoked is not None:
        audit.record(
            db,
            revoked.workspace_id,
            "api_key.revoked",
            user_id,
            key=revoked.name,
            prefix=revoked.prefix,
        )
    await db.commit()
    if revoked is not None:
        log.info("api_key_revoked", api_key_id=str(api_key_id), user_id=str(user_id))


async def authenticate(db: AsyncSession, secret: str) -> ApiKey | None:
    """The active key `secret` is, with last_used_at brought up to date; never commits."""
    key = await db.scalar(
        select(ApiKey).where(ApiKey.key_hash == hash_token(secret), ApiKey.revoked_at.is_(None))
    )
    if key is None:
        return None
    if key.last_used_at is None or key.last_used_at < datetime.now(UTC) - LAST_USED_STEP:
        key.last_used_at = datetime.now(UTC)
        await db.flush()
    return key
