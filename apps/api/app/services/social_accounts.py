"""Social accounts (FR-H8, NFR-C1): the hosted connect flow at the publishing partner, the sync
of what is linked there into consent records, and the profile key publishing reads. Every write
holds the brand's social_accounts advisory lock (not the brand row lock)."""

import uuid
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.safe_http import FetchError
from app.core.security import SecretBox, SecretUnreadable
from app.core.settings import Settings
from app.domain.accounts import Membership
from app.domain.social_accounts import (
    SOCIAL_PLATFORMS,
    AggregatorProfile,
    SocialAccount,
    profile_key_aad,
    read_profile_key,
)
from app.domain.strategy import Platform
from app.providers.aggregator import AggregatorClient, AggregatorError, AggregatorInDoubt
from app.services import audit

ReturnTo = Literal["settings", "onboarding"]
AccountStatus = Literal["connected", "disconnected", "not_connected"]
# Where the partner page sends the member back to, on PUBLIC_WEB_URL.
RETURN_PATHS: dict[ReturnTo, str] = {
    "settings": "/settings/social-accounts?brand={brand_id}",
    "onboarding": "/onboarding?brand={brand_id}&step=accounts",
}
UNAVAILABLE = "Couldn't reach our publishing partner. Try again in a minute."
UNREADABLE = "This brand's publishing connection can't be read."


@dataclass(frozen=True)
class AccountView:
    platform: str
    status: AccountStatus
    handle: str | None
    connected_at: datetime | None


def lock_key(brand_id: uuid.UUID) -> str:
    """The advisory lock connect and sync hold on the brand (hashtextextended(key, 0))."""
    return f"social_accounts:{brand_id}"


async def _lock(db: AsyncSession, brand_id: uuid.UUID) -> None:
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": lock_key(brand_id)},
    )


async def _partner[T](call: Awaitable[T]) -> T:
    try:
        return await call
    except (AggregatorError, AggregatorInDoubt, FetchError):
        raise AppError("aggregator_unavailable", 502, UNAVAILABLE) from None


def _key(box: SecretBox, profile: AggregatorProfile) -> str:
    try:
        return read_profile_key(box, profile.profile_key, profile.brand_id)
    except SecretUnreadable:
        raise AppError("profile_key_unreadable", 409, UNREADABLE) from None


async def _profile(db: AsyncSession, brand_id: uuid.UUID) -> AggregatorProfile | None:
    profile: AggregatorProfile | None = await db.scalar(
        select(AggregatorProfile).where(AggregatorProfile.brand_id == brand_id)
    )
    return profile


async def profile_key(s: AsyncSession, brand_id: uuid.UUID) -> bytes | None:
    """The brand's encrypted profile key, connected or not (an in-doubt re-send's route)."""
    key: bytes | None = await s.scalar(
        select(AggregatorProfile.profile_key).where(AggregatorProfile.brand_id == brand_id)
    )
    return key


async def publish_key(s: AsyncSession, brand_id: uuid.UUID, platform: Platform) -> bytes | None:
    """The brand's encrypted profile key while `platform` is connected, else None (export)."""
    key: bytes | None = await s.scalar(
        select(AggregatorProfile.profile_key)
        .join(SocialAccount, SocialAccount.brand_id == AggregatorProfile.brand_id)
        .where(
            AggregatorProfile.brand_id == brand_id,
            SocialAccount.platform == platform,
            SocialAccount.disconnected_at.is_(None),
        )
    )
    return key


async def connect(
    db: AsyncSession,
    aggregator: AggregatorClient,
    box: SecretBox,
    settings: Settings,
    member: Membership,
    brand_id: uuid.UUID,
    return_to: ReturnTo,
) -> str:
    """The partner page URL; the profile is committed first, so a failed URL call creates no
    second one on retry. Never log the URL or the key."""
    await _lock(db, brand_id)
    profile = await _profile(db, brand_id)
    if profile is None:
        # shortcut: a create whose answer is lost (timeout, reset, a 5xx after the write) leaves an
        # unused partner profile, and the retry creates another (or fails if titles must be
        # unique); look it up by its title (the brand id) once the contract has a profile list call
        key = await _partner(aggregator.create_profile(str(brand_id)))
        profile = AggregatorProfile(
            workspace_id=member.workspace_id,
            brand_id=brand_id,
            profile_key=box.encrypt(key, profile_key_aad(brand_id)),
        )
        db.add(profile)
    else:
        key = _key(box, profile)
        # Platforms linked before keep the previous requester's consent.
        await _sync(db, aggregator, profile, key)
    profile.connect_requested_by_id = member.user_id
    profile.connect_requested_at = func.now()
    await db.commit()  # releases the lock
    redirect = settings.public_web_url + RETURN_PATHS[return_to].format(brand_id=brand_id)
    return await _partner(aggregator.connect_url(key, redirect))


async def sync(
    db: AsyncSession, aggregator: AggregatorClient, box: SecretBox, brand_id: uuid.UUID
) -> list[AccountView]:
    """Reads what is linked at the partner into the consent records; no call without a
    profile."""
    await _lock(db, brand_id)
    profile = await _profile(db, brand_id)
    if profile is not None:
        await _sync(db, aggregator, profile, _key(box, profile))
    await db.commit()
    return await list_accounts(db, brand_id)


async def _sync(
    db: AsyncSession, aggregator: AggregatorClient, profile: AggregatorProfile, key: str
) -> None:
    """One branch per platform: insert (consent from the last connect), update the handle, or
    close the row. No commit."""
    linked = await _partner(aggregator.linked_accounts(key))
    current = {
        a.platform: a
        for a in await db.scalars(
            select(SocialAccount).where(
                SocialAccount.brand_id == profile.brand_id, SocialAccount.disconnected_at.is_(None)
            )
        )
    }
    for platform in SOCIAL_PLATFORMS:
        row = current.get(platform)
        if platform in linked and row is None:
            assert profile.connect_requested_at is not None  # connect sets it with the profile
            db.add(
                SocialAccount(
                    workspace_id=profile.workspace_id,
                    brand_id=profile.brand_id,
                    platform=platform,
                    handle=linked[platform],
                    consented_by_id=profile.connect_requested_by_id,
                    consented_at=profile.connect_requested_at,
                )
            )
            audit.record(
                db,
                profile.workspace_id,
                "social_account.connected",
                profile.connect_requested_by_id,
                by_caller=False,
                brand_id=str(profile.brand_id),
                platform=platform,
                handle=linked[platform] or "",
            )
        elif platform in linked and row is not None:
            row.handle = linked[platform]
        elif row is not None:
            row.disconnected_at = func.now()
            # Found while syncing: whoever unlinked it did so at the partner.
            audit.record(
                db,
                profile.workspace_id,
                "social_account.disconnected",
                None,
                by_caller=False,
                brand_id=str(profile.brand_id),
                platform=platform,
                handle=row.handle or "",
            )


async def list_accounts(db: AsyncSession, brand_id: uuid.UUID) -> list[AccountView]:
    """Per platform: the current row (connected), else the latest closed one (disconnected),
    else not_connected."""
    rows = list(
        await db.scalars(
            select(SocialAccount)
            .where(SocialAccount.brand_id == brand_id)
            .order_by(SocialAccount.created_at, SocialAccount.id)
            .execution_options(populate_existing=True)
        )
    )
    views = []
    for platform in SOCIAL_PLATFORMS:
        mine = [r for r in rows if r.platform == platform]
        current = next((r for r in mine if r.disconnected_at is None), None)
        if current is not None:
            views.append(AccountView(platform, "connected", current.handle, current.created_at))
        elif mine:
            views.append(AccountView(platform, "disconnected", mine[-1].handle, None))
        else:
            views.append(AccountView(platform, "not_connected", None, None))
    return views
