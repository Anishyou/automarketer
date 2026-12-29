"""One-tap approval links (FR-G7): HMAC-signed from their approval_links row, single-use and bound
to the post's version. `tap` walks the decision table of the spec (rows a-k) under a lock on the
link, then the post; decisions go through the review service, which commits them."""

import base64
import hashlib
import hmac
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.permissions import MATRIX, Permission
from app.core.settings import get_settings
from app.domain.accounts import Membership, Role, User, not_deleting
from app.domain.approvals import ApprovalLink
from app.domain.assets import Asset
from app.domain.brands import Brand, BrandProfileVersion
from app.domain.posts import Post, PostVariant
from app.domain.reviews import ReviewEvent
from app.domain.strategy import Platform
from app.providers.publishers.base import Media
from app.providers.storage.base import Storage
from app.services import assets, brand_profile, post_generation, publishing, review
from app.services.post_generation import compose
from app.services.review import UNDO_WINDOW

log = structlog.get_logger()

LIFETIME = timedelta(days=7)
MAX_TOKEN_LENGTH = 128
# PROVIDERS=fake without APPROVAL_LINK_KEY: one key every dev and test process agrees on.
DEV_KEY = "automarketer-development-approval-link-key"  # noqa: S105
LETTERS = {"approve": "a", "skip": "s"}
ACTIONS = {letter: action for action, letter in LETTERS.items()}
HEX_ID = re.compile(r"[0-9a-f]{32}")
APPROVED = ("approved", "scheduled", "publishing", "published", "exported")
REWRITING = ("rejected", "draft", "generating")
DEFAULT_BRAND_NAME = "Your brand"
VIDEO_NOTE = "Slideshow video of {n} photos"


def now() -> datetime:
    """The current time; tests replace it."""
    return datetime.now(UTC)


def _key() -> bytes:
    key = get_settings().approval_link_key
    return (key.get_secret_value() if key is not None else DEV_KEY).encode()


def token(link: ApprovalLink, action: str) -> str:
    """ "{link_id.hex}.{a|s}.{sig}", signed over the link, the action, the post version and the
    expiry, so a resend rebuilds the same token and a changed row invalidates it."""
    letter = LETTERS[action]
    message = f"{link.id.hex}.{letter}.{link.post_version}.{int(link.expires_at.timestamp())}"
    digest = hmac.new(_key(), message.encode(), hashlib.sha256).digest()
    return f"{link.id.hex}.{letter}.{base64.urlsafe_b64encode(digest).rstrip(b'=').decode()}"


def url(link: ApprovalLink, action: str) -> str:
    return f"{get_settings().public_web_url}/a/{token(link, action)}"


def brand_name(profile: BrandProfileVersion | None) -> str:
    return str(profile.fields["name"]["value"]) if profile is not None else DEFAULT_BRAND_NAME


def video_note(asset: Asset | None, media: Media | None) -> str | None:
    """What the digest card and the landing page show in a video's place (FR-G6): None unless
    the live asset's media is not an image."""
    if asset is None or asset.deleted_at is not None or media is None:
        return None
    if media.content_type.startswith("image/"):
        return None
    script = assets.script_of(asset)
    if script is None or not script.scenes:
        return "Video"
    note = VIDEO_NOTE.format(n=len(assets.scene_ids(asset)))
    said = [f"“{s.caption}”" for s in script.scenes if s.caption]
    return f"{note}. On screen: {' '.join(said)}" if said else note


async def slide_media(db: AsyncSession, v: PostVariant) -> list[tuple[Media, str]]:
    """A carousel's photos after the first that weren't deleted, each with its own alt text."""
    platform = cast(Platform, v.platform)
    found = [
        (await publishing.media_for(db, a.id, platform), a.alt_text)
        for a in await post_generation.slides_of(db, v)
    ]
    return [(m, alt) for m, alt in found if m is not None]


def slot_variant(post: Post) -> PostVariant:
    return next((v for v in post.variants if v.platform == post.slot.platform), post.variants[0])


def platforms(post: Post) -> list[str]:
    """The slot's platform first, then the others."""
    first = post.slot.platform
    return [first, *(v.platform for v in post.variants if v.platform != first)]


def shown_of(post: Post) -> dict[str, Any]:
    """What an email shows of the post, stored on its link rows."""
    v = slot_variant(post)
    return {
        "text": v.text,
        "hashtags": list(v.hashtags),
        "starts_at": post.slot.starts_at.isoformat(),
        "platforms": platforms(post),
        "asset_id": str(v.asset_id) if v.asset_id is not None else None,
        "slides": list(v.slides),
        "alt_text": v.alt_text,
    }


async def tap(
    db: AsyncSession,
    storage: Storage,
    token: str,
    action: str | None = None,
    version: int | None = None,
) -> dict[str, Any]:
    """One tap on a link: the page's state, and a decision when nothing else stands in the way.
    `version` (with `action`) is the version the page just showed."""
    link, letter = await _open(db, token)
    post = await review._lock(db, link.workspace_id, link.post_id)
    action = action or ACTIONS[letter]
    at = now()
    view = await _view(db, storage, post)
    current = post.version
    ids = {"link_id": str(link.id), "post_id": str(post.id)}
    mine = link.used_version is not None and link.used_version == current

    def answer(state: str, **values: Any) -> dict[str, Any]:
        log.info("approval_link_tapped", **ids, state=state, reason=values.get("reason"))
        return {**_blank(state, current), **view, **values}

    if at >= link.expires_at:
        log.info("approval_link_tapped", **ids, state="expired")
        details = {
            "brand_name": view["brand"]["name"],
            "expired_at": link.expires_at.isoformat(),
            "waiting": post.status == "needs_review",
            "timezone": view["timezone"],
        }
        raise AppError("approval_link_expired", 410, "This link has expired.", details)
    if mine and link.used_at is not None and at < link.used_at + UNDO_WINDOW:
        return answer(
            "approved" if link.used_action == "approve" else "skipped",
            at=link.used_at,
            undo_until=link.used_at + UNDO_WINDOW,
        )
    if post.status == "failed":
        return answer("open_in_app", reason="failed")
    if post.status in APPROVED:
        approved = await _latest(db, post.id, ["approve"])
        return answer("already_approved", at=approved.created_at if approved else None)
    if mine:
        return answer("used", decision=link.used_action, at=link.used_at)
    if post.status == "skipped":
        skipped = await _latest(db, post.id, ["skip"])
        return answer("used", decision="skip", at=skipped.created_at if skipped else None)
    if post.status in REWRITING:
        rejected = await _latest(db, post.id, ["reject", "regenerate"])
        return answer(
            "open_in_app",
            reason="rewriting",
            at=rejected.created_at if rejected else None,
            by=await _email(db, rejected.actor_id) if rejected else None,
        )
    if post.slot.starts_at <= at:
        return answer("open_in_app", reason="past", at=post.slot.starts_at)
    # Version-bound: content changes (edits, regenerations) after what the reader saw, the email
    # or, with `version`, the page; approve, skip, reject and undo change no content.
    seen = link.post_version if version is None else version
    edits = list(
        await db.scalars(
            select(ReviewEvent)
            .where(
                ReviewEvent.post_id == post.id,
                ReviewEvent.kind.in_(["edit", "regenerated"]),
                ReviewEvent.version > min(seen, link.post_version),
            )
            .order_by(ReviewEvent.id)
        )
    )
    unseen = [e for e in edits if e.version > seen]
    if unseen:
        latest = unseen[-1]
        since_email = [e for e in edits if e.version > link.post_version]
        return answer(
            "changed",
            changes=_changes(link, post, since_email),
            at=latest.created_at,
            by=await _email(db, latest.actor_id),
        )

    # used_at is the transaction's time, which the review event's created_at gets too.
    await db.execute(
        update(ApprovalLink)
        .where(ApprovalLink.id == link.id)
        .values(used_at=func.now(), used_action=action, used_version=current + 1)
    )
    args = (db, link.workspace_id, link.user_id, post.id, current)
    try:
        if action == "approve":
            await review.approve(*args, channel=link.channel)
        else:
            await review.skip(*args, channel=link.channel)
    except AppError as exc:
        await db.rollback()  # the link stays unused
        if exc.code != "post_blocked":
            raise
        return answer("open_in_app", reason="blocked")
    await db.refresh(link)
    assert link.used_at is not None
    return answer(
        "approved" if action == "approve" else "skipped",
        at=link.used_at,
        undo_until=link.used_at + UNDO_WINDOW,
        current_version=current + 1,
    )


def _blank(state: str, current_version: int) -> dict[str, Any]:
    return {
        "state": state,
        "reason": None,
        "decision": None,
        "at": None,
        "by": None,
        "undo_until": None,
        "current_version": current_version,
        "changes": [],
    }


async def undo(db: AsyncSession, storage: Storage, token: str) -> dict[str, Any]:
    """Takes back this link's own decision within the undo window; the link may decide again."""
    link, _ = await _open(db, token)
    post = await review._lock(db, link.workspace_id, link.post_id)
    if link.used_version is None or link.used_version != post.version:
        raise AppError("undo_unavailable", 409, "This can no longer be undone.")
    view = await _view(db, storage, post)
    current = post.version
    ids = {"link_id": str(link.id), "post_id": str(post.id)}
    link.used_at = link.used_action = link.used_version = None
    try:
        await review.undo(db, link.workspace_id, link.user_id, post.id, channel=link.channel)
    except AppError:
        await db.rollback()
        raise
    log.info("approval_link_undone", **ids, state="undone")
    return {**_blank("undone", current + 1), **view}


async def _open(db: AsyncSession, given: str) -> tuple[ApprovalLink, str]:
    """The locked link and the token's letter. Every refusal is the same 404, including a
    recipient who can no longer approve."""
    parts = given.split(".") if len(given) <= MAX_TOKEN_LENGTH else []
    link = None
    if len(parts) == 3 and HEX_ID.fullmatch(parts[0]) and parts[1] in ACTIONS:
        link = await db.scalar(
            select(ApprovalLink)
            .where(ApprovalLink.id == uuid.UUID(hex=parts[0]))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    if (
        link is None
        or not hmac.compare_digest(given.encode(), token(link, ACTIONS[parts[1]]).encode())
        or not await _may_approve(db, link)
    ):
        raise AppError("approval_link_not_found", 404, "This link doesn't work.")
    return link, parts[1]


async def _may_approve(db: AsyncSession, link: ApprovalLink) -> bool:
    role = await db.scalar(
        select(Membership.role).where(
            Membership.workspace_id == link.workspace_id,
            Membership.user_id == link.user_id,
            not_deleting(Membership.workspace_id),
        )
    )
    return role is not None and Role(role) in MATRIX[Permission.edit]


async def _view(db: AsyncSession, storage: Storage, post: Post) -> dict[str, Any]:
    """The brand and the post as it reads now."""
    brand = await db.get(Brand, post.brand_id)
    assert brand is not None  # the post cascades with it
    profile = await brand_profile._current(db, post.workspace_id, post.brand_id)
    v = slot_variant(post)
    media = await publishing._media(db, v)
    asset = (
        await db.scalar(select(Asset).where(Asset.id == v.asset_id, Asset.deleted_at.is_(None)))
        if v.asset_id is not None
        else None
    )
    more = await slide_media(db, v)
    return {
        "brand": {"id": brand.id, "name": brand_name(profile)},
        "timezone": brand.timezone,
        "post": {
            "caption": compose(cast(Platform, v.platform), v.text, v.hashtags),
            "hashtags": v.hashtags,
            "starts_at": post.slot.starts_at,
            "platforms": platforms(post),
            # A video is no <img>; the landing page shows its note instead.
            "photo_url": await storage.signed_url(media.key)
            if media is not None and media.content_type.startswith("image/")
            else None,
            "photo_alt": v.alt_text,
            "more_photos": [
                {"url": await storage.signed_url(m.key), "alt": alt} for m, alt in more
            ],
            "video_note": video_note(asset, media),
        },
    }


def _changes(link: ApprovalLink, post: Post, edits: list[ReviewEvent]) -> list[dict[str, Any]]:
    """What differs between the email and the post now; `other` when only an edit elsewhere
    (another field or platform) did."""
    shown, v = link.shown, slot_variant(post)
    platform = cast(Platform, post.slot.platform)
    out: list[dict[str, Any]] = []
    before = compose(platform, shown["text"], shown["hashtags"])
    after = compose(platform, v.text, v.hashtags)
    if before != after:
        out.append({"field": "caption", "before": before, "after": after})
    if datetime.fromisoformat(shown["starts_at"]) != post.slot.starts_at:
        after_at = post.slot.starts_at.isoformat()
        out.append({"field": "starts_at", "before": shown["starts_at"], "after": after_at})
    photos = [str(v.asset_id) if v.asset_id is not None else None, *v.slides]
    if [shown["asset_id"], *shown.get("slides", [])] != photos:
        out.append({"field": "photo", "before": None, "after": None})
    fields = ("text", "hashtags", "asset_id", "slides")
    seen = {("starts_at", None), *((f, platform) for f in fields)}
    if not out and any(
        (entry["field"], entry["platform"]) not in seen for e in edits for entry in e.diff or []
    ):
        out.append({"field": "other", "before": None, "after": None})
    return out


async def _latest(db: AsyncSession, post_id: uuid.UUID, kinds: list[str]) -> ReviewEvent | None:
    found: ReviewEvent | None = await db.scalar(
        select(ReviewEvent)
        .where(ReviewEvent.post_id == post_id, ReviewEvent.kind.in_(kinds))
        .order_by(ReviewEvent.id.desc())
        .limit(1)
    )
    return found


async def _email(db: AsyncSession, user_id: uuid.UUID | None) -> str | None:
    if user_id is None:
        return None
    found: str | None = await db.scalar(select(User.email).where(User.id == user_id))
    return found
