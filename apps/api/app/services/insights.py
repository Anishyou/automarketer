"""Analytics breakdowns (FR-I2, FR-I3, FR-I6): what works best, the days, the top posts and the CSV
of a brand's window. Everything counts a variant's latest snapshot by the time it was published."""

import csv
import io
import uuid
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.domain.analytics import MetricSnapshot
from app.domain.assets import Asset
from app.domain.calendar import CalendarSlot
from app.domain.links import LinkClick
from app.domain.posts import Post, PostVariant
from app.domain.publishing import PublishAttempt
from app.domain.strategy import Platform
from app.domain.usage import UsageRecord
from app.providers.storage.base import Storage
from app.providers.storage.keys import asset_key
from app.services import analytics, assets, links, post_generation
from app.services.strategy import calendar

TOP = 10
MIN_POSTS = 3  # fewer measured posts say nothing about a pillar, format or hour


@dataclass(frozen=True)
class Sent:
    """One variant that went out: live on its platform, or as an export (never measured)."""

    attempt: PublishAttempt
    variant: PostVariant
    post: Post
    slot: CalendarSlot
    asset: Asset | None
    snapshot: MetricSnapshot | None
    at: datetime  # in the brand's zone

    @property
    def format(self) -> str:
        """What was published, which for a video that couldn't be made is one image."""
        if self.asset is not None and self.asset.type == "video":
            return "video"
        return "carousel" if self.variant.slides else "image"


async def sent_posts(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    w: links.Window,
    platform: Platform | None,
    *,
    exports: bool = False,
) -> list[Sent]:
    """What went out in the window, oldest first."""
    where = [
        Post.brand_id == brand_id,
        Post.workspace_id == workspace_id,
        PublishAttempt.workspace_id == workspace_id,
        PublishAttempt.finished_at >= w.start,
        PublishAttempt.finished_at < w.end,
        *([PublishAttempt.status == "succeeded"] if exports else analytics._live()),
    ]
    if platform is not None:
        where.append(PublishAttempt.platform == platform)
    found = (
        await db.execute(
            select(PublishAttempt, PostVariant, Post, CalendarSlot, Asset)
            .join(PostVariant, PostVariant.id == PublishAttempt.post_variant_id)
            .join(Post, Post.id == PublishAttempt.post_id)
            .join(CalendarSlot, CalendarSlot.id == Post.slot_id)
            .outerjoin(Asset, Asset.id == PostVariant.asset_id)
            .where(*where)
            .order_by(PublishAttempt.finished_at, PublishAttempt.id)
        )
    ).all()
    last = await analytics.latest_of(db, workspace_id, {v.id for _, v, _, _, _ in found})
    tz = calendar.zone(w.timezone)
    return [
        Sent(a, v, p, slot, asset, last.get(v.id), cast(datetime, a.finished_at).astimezone(tz))
        for a, v, p, slot, asset in found
    ]


def _head(brand_id: uuid.UUID, w: links.Window, platform: Platform | None) -> dict[str, Any]:
    return {
        "brand_id": brand_id,
        "timezone": w.timezone,
        "from": w.from_,
        "to": w.to,
        "platform": platform,
    }


def _numbers(items: Collection[Sent]) -> dict[str, Any]:
    snaps = [i.snapshot for i in items if i.snapshot is not None]
    return {
        "posts": len({i.post.id for i in items}),
        "reach": analytics._total(s.reach for s in snaps),
        "engagements": analytics._total(analytics.engagements(s) for s in snaps),
        "saves": analytics._total(s.saves for s in snaps),
        "engagement_rate": analytics.pooled_rate(snaps),
    }


def groups(items: Iterable[Sent], key: Callable[[Sent], str | int]) -> list[dict[str, Any]]:
    """The numbers per value, the best engagement rate first and those without one last."""
    by: dict[str | int, list[Sent]] = {}
    for i in items:
        by.setdefault(key(i), []).append(i)
    out = [
        {
            "value": value,
            "rated_posts": sum(
                1
                for i in group
                if i.snapshot is not None and analytics.engagement_rate(i.snapshot) is not None
            ),
            **_numbers(group),
        }
        for value, group in by.items()
    ]
    return sorted(out, key=lambda g: (-(g["engagement_rate"] or 0), -g["posts"], str(g["value"])))


def best(ranked: list[dict[str, Any]]) -> Any:
    """The value that did best, among those with MIN_POSTS measured posts; None with fewer than two
    of them, because then there is nothing it is better than."""
    known = [g for g in ranked if g["rated_posts"] >= MIN_POSTS]
    if len(known) < 2 or not known[0]["engagement_rate"]:
        return None
    return known[0]["value"]


async def breakdown(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    from_: date | None,
    to: date | None,
    platform: Platform | None,
) -> dict[str, Any]:
    """FR-I2: the numbers per pillar, format and hour of the day, the best of each, and per day."""
    w = await links.window(db, workspace_id, brand_id, from_, to)
    items = await sent_posts(db, workspace_id, brand_id, w, platform)
    by_day: dict[date, list[Sent]] = {}
    for i in items:
        by_day.setdefault(i.at.date(), []).append(i)
    pillars = groups(items, lambda i: i.slot.pillar)
    formats = groups(items, lambda i: i.format)
    hours = groups(items, lambda i: i.at.hour)
    days = [w.from_ + timedelta(days=n) for n in range((w.to - w.from_).days)]
    return {
        **_head(brand_id, w, platform),
        "best_pillar": best(pillars),
        "best_format": best(formats),
        "best_hour": best(hours),
        "pillars": pillars,
        "formats": formats,
        "hours": hours,
        "days": [{"date": d, **_numbers(by_day.get(d, []))} for d in days],
    }


async def top_posts(
    db: AsyncSession,
    storage: Storage,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    from_: date | None,
    to: date | None,
    platform: Platform | None,
) -> dict[str, Any]:
    """FR-I3: the TOP variants by engagements, then reach, with what they were made from."""
    w = await links.window(db, workspace_id, brand_id, from_, to)
    ranked = [
        (n, i.snapshot.reach or 0, i)
        for i in await sent_posts(db, workspace_id, brand_id, w, platform)
        if i.snapshot is not None and (n := analytics.engagements(i.snapshot)) is not None
    ]
    ranked.sort(key=lambda r: (-r[0], -r[1], str(r[2].variant.id)))
    top = [i for _, _, i in ranked[:TOP]]
    clicks = await link_clicks(db, top)
    costs = await _costs(db, workspace_id, top)
    images = await pictures(db, storage, {i.variant.id: i.asset for i in top if i.asset})
    return {
        **_head(brand_id, w, platform),
        "items": [
            {
                "post_id": i.post.id,
                "platform": i.variant.platform,
                "published_at": i.attempt.finished_at,
                "url": i.attempt.url if i.attempt.unpublished_at is None else None,
                "text": i.variant.text,
                "image_url": images.get(i.variant.id),
                "alt_text": i.variant.alt_text,
                "pillar": i.slot.pillar,
                "format": i.format,
                "idea": i.slot.idea,
                "image_prompt": _image_prompt(i.asset),
                **{f: v for f, v in _numbers([i]).items() if f != "posts"},
                "link_clicks": clicks.get(i.variant.id, 0),
                "cost_usd": costs.get(i.post.slot_id, Decimal(0)),
            }
            for i in top
        ],
    }


def _image_prompt(asset: Asset | None) -> str | None:
    """A rendered video keeps its script in prompt_used, which is no image prompt."""
    return None if asset is None or assets.is_rendered(asset) else asset.prompt_used


async def link_clicks(db: AsyncSession, items: Iterable[Sent]) -> dict[uuid.UUID, int]:
    """Short-link clicks per variant, whenever they were made."""
    ids = [i.variant.id for i in items]
    return await links._counts(db, LinkClick.post_variant_id, LinkClick.post_variant_id.in_(ids))


async def _costs(
    db: AsyncSession, workspace_id: uuid.UUID, items: Iterable[Sent]
) -> dict[uuid.UUID, Decimal]:
    """What the AI providers charged per slot, as `analytics.post_cost` for one post."""
    found = await db.execute(
        select(UsageRecord.slot_id, func.sum(UsageRecord.cost_usd))
        .where(
            UsageRecord.workspace_id == workspace_id,
            UsageRecord.slot_id.in_({i.post.slot_id for i in items}),
        )
        .group_by(UsageRecord.slot_id)
    )
    return {slot_id: cost for slot_id, cost in found if slot_id is not None}


async def pictures(
    db: AsyncSession, storage: Storage, visuals: Mapping[uuid.UUID, Asset]
) -> dict[uuid.UUID, str]:
    """A signed thumbnail per variant whose photo (a video's first scene) still exists."""
    shown: dict[uuid.UUID, uuid.UUID] = {}
    for variant_id, visual in visuals.items():
        scenes = assets.scene_ids(visual) if assets.is_rendered(visual) else []
        shown[variant_id] = scenes[0] if scenes else visual.id
    thumb = aliased(Asset)
    found = await db.execute(
        select(Asset, thumb)
        .outerjoin(
            thumb,
            and_(
                thumb.parent_id == Asset.id,
                thumb.variant == "thumbnail",
                thumb.deleted_at.is_(None),
            ),
        )
        .where(Asset.id.in_(set(shown.values())), Asset.deleted_at.is_(None), Asset.type == "image")
    )
    urls = {}
    for asset, small in found:
        a = small or asset
        key = asset_key(a.workspace_id, a.brand_id, a.id, a.ext)
        urls[asset.id] = await storage.signed_url(key, assets.URL_EXPIRES_IN)
    return {variant: urls[asset] for variant, asset in shown.items() if asset in urls}


COLUMNS = (
    "post_id",
    "platform",
    "published_at",
    "status",
    "pillar",
    "format",
    "caption",
    "url",
    "measured_after",
    *analytics.METRICS,
    "engagements",
    "engagement_rate",
    "link_clicks",
    "cost_usd",
)


async def posts_csv(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    from_: date | None,
    to: date | None,
    platform: Platform | None,
) -> tuple[links.Window, str]:
    """FR-I6: one row per post and platform that went out in the window, exports too."""
    w = await links.window(db, workspace_id, brand_id, from_, to)
    items = await sent_posts(db, workspace_id, brand_id, w, platform, exports=True)
    clicks = await link_clicks(db, items)
    costs = await _costs(db, workspace_id, items)
    out = io.StringIO()
    out.write("\ufeff")  # so Excel reads it as UTF-8
    rows = csv.writer(out)
    rows.writerow(COLUMNS)
    for i in items:
        s = i.snapshot
        status = "exported" if i.attempt.export_key is not None else "published"
        rows.writerow(
            [
                i.post.id,
                i.variant.platform,
                i.at.isoformat(timespec="seconds"),
                status if i.attempt.unpublished_at is None else "removed",
                _cell(i.slot.pillar),
                i.format,
                _cell(
                    post_generation.compose(
                        cast(Platform, i.variant.platform), i.variant.text, i.variant.hashtags
                    )
                ),
                _cell(i.attempt.url or ""),
                *(
                    [""] * (len(analytics.METRICS) + 3)
                    if s is None
                    else [
                        s.horizon,
                        *(getattr(s, f) for f in analytics.METRICS),
                        analytics.engagements(s),
                        analytics.engagement_rate(s),
                    ]
                ),
                clicks.get(i.variant.id, 0),
                costs.get(i.post.slot_id, Decimal(0)),
            ]
        )
    return w, out.getvalue()


def _cell(value: str) -> str:
    """Text a spreadsheet would run as a formula gets an apostrophe, so it stays text."""
    return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value
