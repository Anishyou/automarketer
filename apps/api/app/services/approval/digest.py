"""The approval digest (FR-G6): when a brand's email is due (`next_digest_at`, daily or on
Mondays at 08:00 brand-local, held past quiet hours), the scheduler tick's step that enqueues the
`digest` jobs (`schedule`), and the job itself (`send`): one email per member who may approve,
each post with its one-tap Approve and Skip links (FR-G7), and one WhatsApp message per post for
who connected a number."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from operator import attrgetter
from pathlib import Path
from typing import Any

import structlog
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import contains_eager

from app.core.permissions import MATRIX, Permission
from app.core.settings import get_settings
from app.domain.accounts import Membership, User, not_deleting
from app.domain.approvals import ApprovalLink, LinkChannel
from app.domain.assets import Asset
from app.domain.brands import Brand
from app.domain.calendar import CalendarSlot
from app.domain.posts import Post, PostVariant
from app.providers.email.base import Email, EmailError, EmailProvider
from app.providers.messenger.base import Message, Messenger, MessengerError
from app.providers.publishers.base import Media
from app.providers.storage.base import MAX_EXPIRES_IN, Storage
from app.services import brand_profile, publishing, review
from app.services.approval.links import (
    LIFETIME,
    brand_name,
    shown_of,
    slide_media,
    token,
    url,
    video_note,
)
from app.services.publishing import CLAIM_LIMIT
from app.services.strategy.calendar import to_utc, zone
from app.workers.queue import JobContext, JobQueue

log = structlog.get_logger()

DIGEST_TIME = "08:00"
WEEKDAYS = ("Monday", "Tuesday")  # a weekly send, or one quiet hours moved to the next day
DIGEST_MAX = 10  # posts with links in one email
SEARCH_DAYS = 9  # the day before `after`, then a week and a day: always holds a send
MESSAGE_TEXT = 600  # a caption's characters in a WhatsApp message, whose limit is 1,024 in all
MESSAGE_PHOTO_BYTES = 5 * 1024 * 1024  # WhatsApp takes JPEG and PNG up to this
SKIPPED = {"outcome": "skipped"}
PLATFORM_NAMES = {
    "instagram": "Instagram",
    "facebook": "Facebook",
    "gbp": "Google Business",
    "linkedin": "LinkedIn",
}
TEMPLATES = Environment(
    loader=FileSystemLoader(Path(__file__).with_name("templates")),
    autoescape=select_autoescape(["html"]),
    undefined=StrictUndefined,
    keep_trailing_newline=True,
)


def now() -> datetime:
    """The current time; tests replace it."""
    return datetime.now(UTC)


def next_digest_at(
    after: datetime, cadence: str, tz_name: str, quiet: tuple[time, time] | None
) -> datetime:
    """The first send strictly after `after`: 08:00 brand-local every day (`daily`) or on
    Mondays (`weekly`), moved to the end of the quiet window [start, end) when 08:00 falls in
    it; a window that wraps midnight and starts by 08:00 ends the next day."""
    tz = zone(tz_name)
    offset, at = send_slot(quiet)
    # From the day before: a wrapping window can put yesterday's send after `after`.
    first = after.astimezone(tz).date() - timedelta(days=1)
    for i in range(SEARCH_DAYS):
        day = first + timedelta(days=i)
        if cadence == "weekly" and day.weekday() != 0:
            continue
        found = to_utc(day + timedelta(days=offset), at.isoformat(), tz)
        if found > after:
            return found
    raise AssertionError("no digest time in the search window")  # unreachable for daily/weekly


def send_slot(quiet: tuple[time, time] | None) -> tuple[int, time]:
    """When a planned 08:00 send goes out: (days after the planned day, local time)."""
    planned = time.fromisoformat(DIGEST_TIME)
    if quiet is None:
        return 0, planned
    start, end = quiet
    if (start < end and start <= planned < end) or (start > end and planned < end):
        return 0, end
    if start > end and start <= planned:
        return 1, end
    return 0, planned


def _quiet(brand: Brand) -> tuple[time, time] | None:
    if brand.quiet_start is None or brand.quiet_end is None:
        return None
    return brand.quiet_start, brand.quiet_end


async def schedule(engine: AsyncEngine) -> int:
    """The tick's digest step: due times for brands without one, then each due brand moves to
    its next send (missed periods are not sent twice); due brands with a future post waiting for
    review get one `digest` job per (workspace, cadence, zone, due time). Returns the jobs."""
    at = now()
    async with AsyncSession(engine) as s, s.begin():
        fresh = await s.scalars(
            select(Brand)
            .where(Brand.digest != "off", Brand.digest_due_at.is_(None))
            .order_by(Brand.id)
            .limit(CLAIM_LIMIT)
            .with_for_update(skip_locked=True)
        )
        for brand in fresh:
            brand.digest_due_at = next_digest_at(at, brand.digest, brand.timezone, _quiet(brand))
        due = list(
            await s.scalars(
                select(Brand)
                .where(
                    Brand.digest != "off",
                    Brand.digest_due_at <= at,
                    not_deleting(Brand.workspace_id),
                )
                .order_by(Brand.digest_due_at, Brand.id)
                .limit(CLAIM_LIMIT)
                .with_for_update(skip_locked=True)
            )
        )
        waiting = set(
            await s.scalars(
                select(Post.brand_id)
                .join(CalendarSlot, CalendarSlot.id == Post.slot_id)
                .where(
                    Post.brand_id.in_([b.id for b in due]),
                    Post.status == "needs_review",
                    CalendarSlot.starts_at > at,
                )
                .distinct()
            )
        )
        groups: dict[tuple[uuid.UUID, str, str, datetime], list[str]] = {}
        for brand in due:
            was = brand.digest_due_at
            assert was is not None
            brand.digest_due_at = next_digest_at(at, brand.digest, brand.timezone, _quiet(brand))
            if brand.id in waiting:
                key = (brand.workspace_id, brand.digest, brand.timezone, was)
                groups.setdefault(key, []).append(str(brand.id))
        for (workspace_id, _, _, was), ids in groups.items():
            brand_ids, due_at = sorted(ids), was.isoformat()
            await JobQueue.enqueue(
                s,
                workspace_id=workspace_id,
                type="digest",
                payload={"brand_ids": brand_ids, "due_at": due_at},
                dedupe_key=f"digest:{brand_ids[0]}:{due_at}",
                max_attempts=3,  # email failures are transient
            )
        return len(groups)


@dataclass(frozen=True)
class Card:
    """One post in the email, with its links."""

    brand: str
    text: str
    hashtags: list[str]
    goes_out: str
    where: str
    photo_url: str | None
    photo_alt: str
    approve_url: str
    skip_url: str
    more_photos: tuple[tuple[str, str], ...] = ()  # a carousel's other photos: (url, alt)
    video_note: str | None = None  # in place of the image, which an <img> can't show for a video
    media: Media | None = None  # what `photo_url` serves


@dataclass(frozen=True)
class Digest:
    """Everything one email says; `render` turns it into the email."""

    to: str
    total: int  # posts that can be approved
    blocked: int  # posts that need a fix first
    cards: list[Card]
    brands: list[str]  # the job's brands, for the footer
    going_out: list[str]  # the brands with posts in this email
    first_day: str
    cadence: str
    send_day: str  # weekly: the weekday it arrives, Monday unless quiet hours move it
    send_time: str
    until: str | None  # when the links expire; None without links
    web: str


def render(d: Digest) -> Email:
    """The email: an HTML part and a plain-text part with the same copy and links."""
    if d.total:
        subject = (
            "1 post is ready for your OK"
            if d.total == 1
            else f"{d.total} posts are ready for your OK"
        )
    else:
        subject = (
            "1 post needs a fix before it can go out"
            if d.blocked == 1
            else f"{d.blocked} posts need a fix before they can go out"
        )
    verb = "has" if len(d.going_out) == 1 else "have"
    preheader = f"{_names(d.going_out)} {verb} posts going out from {d.first_day}." + (
        " One tap approves each one." if d.cards else " They need a fix first."
    )
    values = {
        "d": d,
        "subject": subject,
        "preheader": preheader,
        "more": (
            "1 more needs a fix before it can go out."
            if d.blocked == 1
            else f"{d.blocked} more need a fix before they can go out."
        ),
        "every": "every day" if d.cadence == "daily" else f"every {d.send_day}",
        "brand_names": _names(d.brands),
        "review_url": f"{d.web}/review",
        "settings_url": f"{d.web}/settings/notifications",
        "max_shown": DIGEST_MAX,
    }
    return Email(
        to=d.to,
        subject=subject,
        text=TEMPLATES.get_template("digest.txt").render(values),
        html=TEMPLATES.get_template("digest.html").render(values),
    )


async def send(
    engine: AsyncEngine,
    email: EmailProvider,
    messenger: Messenger | None,
    storage: Storage,
    *,
    ctx: JobContext,
    brand_ids: Sequence[uuid.UUID],
    due_at: datetime,
) -> dict[str, Any]:
    """The digest job. Per recipient: link rows first (committed), then the email rendered only
    from them, then sent_at; a retry skips recipients already sent and resends the others with
    the same rows, so a link in a sent email always exists (NFR-R1). The same goes for each
    WhatsApp message, which has rows of its own."""
    at = now()
    async with AsyncSession(engine, expire_on_commit=False) as db:
        found_brands = list(
            await db.scalars(
                select(Brand)
                .where(Brand.id.in_(brand_ids), Brand.workspace_id == ctx.workspace_id)
                .order_by(Brand.id)
            )
        )
        brands = [b for b in found_brands if b.digest != "off"]
        if not brands:
            return SKIPPED
        # Every brand of the job: rows from an earlier attempt still render after one goes off.
        names = {
            b.id: brand_name(await brand_profile._current(db, ctx.workspace_id, b.id))
            for b in found_brands
        }
        zones = {b.id: zone(b.timezone) for b in found_brands}
        roles = [r.value for r in MATRIX[Permission.edit]]
        recipients = (
            await db.execute(
                select(User.id, User.email, Membership.approval_emails, Membership.whatsapp)
                .join(Membership, Membership.user_id == User.id)
                .where(
                    Membership.workspace_id == ctx.workspace_id,
                    Membership.role.in_(roles),
                    or_(Membership.approval_emails, Membership.whatsapp.is_not(None)),
                )
                .order_by(User.email)
            )
        ).all()
        posts = list(
            await db.scalars(
                select(Post)
                .join(Post.slot)
                .options(contains_eager(Post.slot))
                .where(
                    Post.brand_id.in_([b.id for b in brands]),
                    Post.status == "needs_review",
                    CalendarSlot.starts_at > at,
                )
                .order_by(CalendarSlot.starts_at, Post.id)
            )
        )
        approvable: list[Post] = []
        blocked: list[Post] = []
        for post in posts:
            (blocked if await review._blocks(db, post) else approvable).append(post)
        if not posts:
            return SKIPPED
        tz = zones[brands[0].id]  # a job's brands share their zone and cadence
        offset, send_at = send_slot(_quiet(brands[0]))
        emails = messages = failed = 0
        for user_id, address, by_email, phone in recipients:
            await ctx.raise_if_cancelled()
            if phone is not None and messenger is not None:
                sent_now, missed = await _message(
                    db, messenger, storage, ctx, user_id, phone, approvable, blocked, names, zones
                )
                messages, failed = messages + sent_now, failed + missed
            if not by_email:
                continue
            links = await _links(db, ctx, user_id, "email", approvable, blocked)
            if any(link.sent_at is not None for link in links):
                continue
            brand_of = await _brands_of(db, links)
            cards = [await _card(db, storage, link, names, zones, brand_of) for link in links]
            going_out = [names[brand_of[link.post_id]] for link in links] or [
                names[p.brand_id] for p in blocked
            ]
            starts = [datetime.fromisoformat(link.shown["starts_at"]) for link in links] or [
                p.slot.starts_at for p in blocked
            ]
            message = render(
                Digest(
                    to=address,
                    total=links[0].total if links else len(approvable),
                    blocked=links[0].blocked if links else len(blocked),
                    cards=cards,
                    brands=[names[b.id] for b in brands],
                    going_out=list(dict.fromkeys(going_out)),
                    first_day=_day(min(starts).astimezone(tz)),
                    cadence=brands[0].digest,
                    send_day=WEEKDAYS[offset],
                    send_time=f"{send_at:%H:%M}",
                    until=_day(links[0].expires_at.astimezone(tz)) if links else None,
                    web=get_settings().public_web_url,
                )
            )
            # One address that can't be reached must not cost the others their email: the job
            # fails after them, and its retry sends only to whoever is still unsent.
            try:
                await email.send(message)
            except EmailError:
                failed += 1
                log.warning("digest_send_failed", job_id=str(ctx.job_id), user_id=str(user_id))
                continue
            sent = now()
            for link in links:
                link.sent_at = sent
            await db.commit()
            emails += 1
            log.info("digest_sent", job_id=str(ctx.job_id), user_id=str(user_id), posts=len(links))
    if failed:
        raise EmailError(f"{failed} digest emails or messages could not be sent")
    return {
        "outcome": "sent",
        "emails": emails,
        "messages": messages,
        "posts": len(approvable),
        "blocked": len(blocked),
    }


async def _links(
    db: AsyncSession,
    ctx: JobContext,
    user_id: uuid.UUID,
    channel: LinkChannel,
    approvable: Sequence[Post],
    blocked: Sequence[Post],
) -> list[ApprovalLink]:
    """The recipient's rows on the channel, in the posts' order: an earlier attempt's, else new
    ones, committed."""
    links = list(
        await db.scalars(
            select(ApprovalLink).where(
                ApprovalLink.job_id == ctx.job_id,
                ApprovalLink.user_id == user_id,
                ApprovalLink.channel == channel,
            )
        )
    )
    if not links and approvable:
        expires_at = now() + LIFETIME
        links = [
            ApprovalLink(
                workspace_id=ctx.workspace_id,
                post_id=p.id,
                user_id=user_id,
                job_id=ctx.job_id,
                channel=channel,
                post_version=p.version,
                shown=shown_of(p),
                total=len(approvable),
                blocked=len(blocked),
                expires_at=expires_at,
            )
            for p in approvable[:DIGEST_MAX]
        ]
        # In post id order, the order approve_many locks posts in: the FK checks lock them.
        db.add_all(sorted(links, key=attrgetter("post_id")))
        await db.commit()
    return sorted(links, key=_order)


async def _brands_of(db: AsyncSession, links: Sequence[ApprovalLink]) -> dict[uuid.UUID, uuid.UUID]:
    found = await db.execute(
        select(Post.id, Post.brand_id).where(Post.id.in_([link.post_id for link in links]))
    )
    return {post_id: brand_id for post_id, brand_id in found}


async def _message(
    db: AsyncSession,
    messenger: Messenger,
    storage: Storage,
    ctx: JobContext,
    user_id: uuid.UUID,
    phone: str,
    approvable: Sequence[Post],
    blocked: Sequence[Post],
    names: dict[uuid.UUID, str],
    zones: dict[uuid.UUID, tzinfo],
) -> tuple[int, int]:
    """One WhatsApp message per post that can be approved; returns (sent, failed). Posts that need
    a fix first are left to the email and the app."""
    links = await _links(db, ctx, user_id, "whatsapp", approvable, blocked)
    brand_of = await _brands_of(db, links)
    sent = failed = 0
    for link in links:
        if link.sent_at is not None:
            continue
        await ctx.raise_if_cancelled()
        card = await _card(db, storage, link, names, zones, brand_of)
        try:
            await messenger.send(message_of(phone, card, link))
        except MessengerError as exc:
            failed += 1
            log.warning(
                "digest_message_failed",
                job_id=str(ctx.job_id),
                user_id=str(user_id),
                error=str(exc),
            )
            continue
        link.sent_at = now()
        await db.commit()
        sent += 1
    if sent:
        log.info("digest_messages_sent", job_id=str(ctx.job_id), user_id=str(user_id), posts=sent)
    return sent, failed


def message_of(phone: str, card: Card, link: ApprovalLink) -> Message:
    """The post with its Approve and Skip buttons."""
    said = f"[{card.video_note}] {card.text}" if card.video_note else card.text
    media = card.media
    photo = (
        card.photo_url
        if media is not None
        and media.content_type in ("image/jpeg", "image/png")
        and media.size_bytes is not None
        and media.size_bytes <= MESSAGE_PHOTO_BYTES
        else None
    )
    return Message(
        to=phone,
        template="approval" if photo else "approval_text",
        params=(card.brand, card.goes_out, card.where, shorten(said, MESSAGE_TEXT)),
        links=(token(link, "approve"), token(link, "skip")),
        image_url=photo,
    )


def shorten(said: str, limit: int) -> str:
    """At most `limit` characters, cut after a whole word."""
    said = " ".join(said.split())
    if len(said) <= limit:
        return said
    cut = said[: limit - 1]
    return (cut.rsplit(" ", 1)[0] or cut).rstrip() + "…"


async def _card(
    db: AsyncSession,
    storage: Storage,
    link: ApprovalLink,
    names: dict[uuid.UUID, str],
    zones: dict[uuid.UUID, tzinfo],
    brand_of: dict[uuid.UUID, uuid.UUID],
) -> Card:
    """A post as the link's row recorded it, with an image URL that works as long as the link."""
    shown, brand_id = link.shown, brand_of[link.post_id]
    photo_url, alt, note, media = None, "", None, None
    more: list[tuple[str, str]] = []
    if shown["asset_id"] is not None:
        asset = await db.scalar(
            select(Asset).where(
                Asset.id == uuid.UUID(shown["asset_id"]), Asset.deleted_at.is_(None)
            )
        )
        variant = (
            PostVariant(
                workspace_id=link.workspace_id,
                asset_id=asset.id,
                platform=shown["platforms"][0],
                slides=shown.get("slides", []),
            )
            if asset
            else None
        )
        media = await publishing._media(db, variant) if variant is not None else None
        note = video_note(asset, media)
        if asset is not None and variant is not None and media is not None and note is None:
            left = int((link.expires_at - now()).total_seconds())
            expires = max(1, min(MAX_EXPIRES_IN, left))
            photo_url = await storage.signed_url(media.key, expires)
            more = [
                (await storage.signed_url(m.key, expires), alt)
                for m, alt in await slide_media(db, variant)
            ]
            alt = shown.get("alt_text") or asset.alt_text  # the variant's, as the landing page
    return Card(
        brand=names[brand_id],
        text=shown["text"],
        hashtags=shown["hashtags"],
        goes_out=_when(datetime.fromisoformat(shown["starts_at"]).astimezone(zones[brand_id])),
        where=", ".join(PLATFORM_NAMES.get(p, p) for p in shown["platforms"]),
        photo_url=photo_url,
        photo_alt=alt,
        approve_url=url(link, "approve"),
        skip_url=url(link, "skip"),
        more_photos=tuple(more),
        video_note=note,
        media=media if photo_url else None,
    )


def _order(link: ApprovalLink) -> tuple[datetime, uuid.UUID]:
    """The email's order, which is the posts' (starts_at, id)."""
    return datetime.fromisoformat(link.shown["starts_at"]), link.post_id


def _names(names: Sequence[str]) -> str:
    """ "A", "A and B", "A, B and C"."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _day(at: datetime | date) -> str:
    return f"{at:%a} {at.day} {at:%b}"  # EEE d MMM


def _when(at: datetime) -> str:
    return f"{_day(at)}, {at:%H:%M}"  # EEE d MMM, HH:mm
