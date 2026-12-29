"""Analytics (FR-I1, FR-I2, FR-I3): metrics pulls on the HORIZONS schedule after a variant goes
live, MetricSnapshot rows, the per-post metrics and the minimal brand overview."""

import uuid
from collections.abc import Collection, Iterable, Mapping
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, cast, get_args

import structlog
from sqlalchemy import Integer, String, Uuid, case, func, literal, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from uuid_utils.compat import uuid7

from app.core.errors import AppError
from app.domain.analytics import Horizon, MetricSnapshot
from app.domain.posts import Post, PostVariant
from app.domain.publishing import PublishAttempt
from app.domain.strategy import Platform
from app.domain.usage import UsageRecord
from app.providers.publishers.base import Publisher, PublishError
from app.services import links, social_accounts
from app.services.strategy import calendar
from app.workers.queue import JobContext, JobQueue

log = structlog.get_logger()

# In pull order: a horizon's position here is its order everywhere (as text, "14d" < "1h").
HORIZONS: dict[Horizon, timedelta] = {
    "1h": timedelta(hours=1),
    "24h": timedelta(hours=24),
    "72h": timedelta(hours=72),
    "7d": timedelta(days=7),
    **{cast(Horizon, f"{d}d"): timedelta(days=d) for d in range(14, 85, 7)},
}
ORDER = {h: i for i, h in enumerate(HORIZONS)}
METRICS = ("impressions", "reach", "likes", "comments", "shares", "saves", "clicks")
ENGAGEMENTS = ("likes", "comments", "shares", "saves")
PULL_ATTEMPTS = 8  # backoff 10 s to 640 s, about 21 minutes in all


def engagements(s: MetricSnapshot) -> int | None:
    values = [v for v in (getattr(s, f) for f in ENGAGEMENTS) if v is not None]
    return sum(values) if values else None


def engagement_rate(s: MetricSnapshot) -> float | None:
    """Engagements over reach, a 4-decimal fraction, uncapped."""
    e = engagements(s)
    if e is None or not s.reach:
        return None
    return round(e / s.reach, 4)


def latest(snapshots: Iterable[MetricSnapshot]) -> MetricSnapshot | None:
    return max(snapshots, key=lambda s: ORDER[cast(Horizon, s.horizon)], default=None)


def _live() -> tuple[Any, ...]:
    """A variant went live on a platform: a succeeded attempt with a remote id, not an export."""
    return (
        PublishAttempt.status == "succeeded",
        PublishAttempt.remote_id.is_not(None),
        PublishAttempt.export_key.is_(None),
    )


async def schedule(s: AsyncSession, attempt: PublishAttempt) -> None:
    """One metrics_pull job per horizon after the attempt went live (no commit)."""
    now = await s.scalar(select(func.now()))  # the transaction time: the attempt's finished_at
    assert now is not None
    for h, span in HORIZONS.items():
        await JobQueue.enqueue(
            s,
            workspace_id=attempt.workspace_id,
            type="metrics_pull",
            payload={"publish_attempt_id": str(attempt.id), "horizon": h},
            run_after=now + span,
            dedupe_key=f"metrics:{attempt.post_variant_id}:{h}",
            max_attempts=PULL_ATTEMPTS,
        )


def _outcome(name: str, **extra: str) -> dict[str, Any]:
    return {"outcome": name, **extra}


async def pull(
    engine: AsyncEngine,
    publishers: Mapping[Platform, Publisher],
    *,
    ctx: JobContext,
    attempt_id: uuid.UUID,
    horizon: Horizon,
) -> dict[str, Any]:
    """One horizon's metrics for one live attempt. Writes only metric_snapshots."""
    async with AsyncSession(engine, expire_on_commit=False) as s:
        row = (
            await s.execute(
                select(PublishAttempt, Post.brand_id)
                .join(Post, Post.id == PublishAttempt.post_id)
                .where(
                    PublishAttempt.id == attempt_id,
                    PublishAttempt.workspace_id == ctx.workspace_id,
                )
            )
        ).one_or_none()
        if row is None:
            return _outcome("skipped")
        attempt, brand_id = row
        if (
            attempt.status != "succeeded"
            or attempt.remote_id is None
            or attempt.export_key is not None
            or attempt.unpublished_at is not None
        ):
            return _outcome("skipped")
        taken = await s.scalar(
            select(MetricSnapshot.id).where(
                MetricSnapshot.post_variant_id == attempt.post_variant_id,
                MetricSnapshot.horizon == horizon,
            )
        )
        if taken is not None:
            return _outcome("skipped")
        platform = cast(Platform, attempt.platform)
        fields = {
            "post_variant_id": attempt.post_variant_id,
            "platform": platform,
            "horizon": horizon,
        }
        key = None
        if attempt.via_aggregator:
            key = await social_accounts.profile_key(s, brand_id)
            if key is None:
                log.info("metrics_pull_failed", **fields, code="account_disconnected")
                return _outcome("failed", code="account_disconnected")
    await ctx.raise_if_cancelled()
    try:
        metrics = await publishers[platform].fetch_metrics(
            attempt.remote_id, brand_id=brand_id, platform=platform, aggregator_profile_key=key
        )
    except PublishError as exc:
        if exc.retryable:
            raise AppError(exc.code, 502, exc.message) from None
        log.info("metrics_pull_failed", **fields, code=exc.code)
        return _outcome("failed", code=exc.code)
    if metrics is None:
        return _outcome("no_metrics")
    await ctx.raise_if_cancelled()
    values = [literal(getattr(metrics, f), Integer) for f in METRICS]
    # From the attempt row, so a post deleted meanwhile inserts nothing instead of an FK error.
    stmt = (
        insert(MetricSnapshot)
        .from_select(
            ["id", "workspace_id", "post_id", "post_variant_id", "platform", "horizon", *METRICS],
            select(
                literal(uuid7(), Uuid),
                PublishAttempt.workspace_id,
                PublishAttempt.post_id,
                PublishAttempt.post_variant_id,
                PublishAttempt.platform,
                literal(horizon, String),
                *values,
            ).where(
                PublishAttempt.id == attempt_id,
                PublishAttempt.status == "succeeded",
                PublishAttempt.unpublished_at.is_(None),  # removed during the fetch
            ),
        )
        .on_conflict_do_nothing(index_elements=["post_variant_id", "horizon"])
        .returning(MetricSnapshot.id)
    )
    async with AsyncSession(engine, expire_on_commit=False) as s:
        stored = await s.scalar(stmt)
        await s.commit()
    return _outcome("skipped" if stored is None else "stored")


def snapshot_out(s: MetricSnapshot) -> dict[str, Any]:
    return {
        "horizon": s.horizon,
        "fetched_at": s.created_at,
        **{f: getattr(s, f) for f in METRICS},
        "engagements": engagements(s),
        "engagement_rate": engagement_rate(s),
    }


async def post_metrics(
    db: AsyncSession, workspace_id: uuid.UUID, post_id: uuid.UUID
) -> dict[str, Any]:
    """Each variant's snapshots, in Platform order; a variant that never went live has none."""
    found = await db.scalar(
        select(Post.id).where(Post.id == post_id, Post.workspace_id == workspace_id)
    )
    if found is None:  # deleted after authorize
        raise AppError("post_not_found", 404, "Post not found")
    variants = (
        await db.scalars(
            select(PostVariant).where(
                PostVariant.post_id == post_id, PostVariant.workspace_id == workspace_id
            )
        )
    ).all()
    live = await db.execute(
        select(
            PublishAttempt.post_variant_id,
            PublishAttempt.finished_at,
            PublishAttempt.unpublished_at,
        ).where(
            PublishAttempt.post_id == post_id, PublishAttempt.workspace_id == workspace_id, *_live()
        )
    )
    published: dict[uuid.UUID, datetime] = {}
    removed: set[uuid.UUID] = set()
    for variant_id, at, unpublished_at in live.all():
        if at is not None:  # succeeded: always set
            published[variant_id] = at
        if unpublished_at is not None:
            removed.add(variant_id)
    by_variant: dict[uuid.UUID, list[MetricSnapshot]] = {}
    for snap in await db.scalars(
        select(MetricSnapshot).where(
            MetricSnapshot.post_id == post_id, MetricSnapshot.workspace_id == workspace_id
        )
    ):
        by_variant.setdefault(snap.post_variant_id, []).append(snap)
    now = calendar.now()
    order = get_args(Platform)
    out = []
    for v in sorted(variants, key=lambda v: order.index(v.platform)):
        at = published.get(v.id)
        snaps: list[MetricSnapshot] = []
        next_pull = None
        if at is not None:
            snaps = sorted(by_variant.get(v.id, []), key=lambda s: ORDER[cast(Horizon, s.horizon)])
            if v.id not in removed:  # an unpublished post is no longer pulled
                next_pull = next((at + span for span in HORIZONS.values() if at + span > now), None)
        last = latest(snaps)
        out.append(
            {
                "post_variant_id": v.id,
                "platform": v.platform,
                "measured": at is not None,
                "published_at": at,
                "next_pull_at": next_pull,
                "latest": None if last is None else snapshot_out(last),
                "snapshots": [snapshot_out(s) for s in snaps],
            }
        )
    return {"post_id": post_id, "variants": out}


def _total(values: Iterable[int | None]) -> int | None:
    kept = [v for v in values if v is not None]
    return sum(kept) if kept else None


def pooled_rate(snapshots: Iterable[MetricSnapshot]) -> float | None:
    """Engagements over reach across the snapshots that have both numbers, so it is generally not
    the total engagements over the total reach."""
    rated = [
        (e, s.reach) for s in snapshots if (e := engagements(s)) is not None and (s.reach or 0) > 0
    ]
    return round(sum(e for e, _ in rated) / sum(r or 0 for _, r in rated), 4) if rated else None


async def latest_of(
    db: AsyncSession, workspace_id: uuid.UUID, variant_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, MetricSnapshot]:
    """Each variant's snapshot of the latest horizon pulled; a variant without one is missing."""
    if not variant_ids:
        return {}
    order = case(dict(ORDER), value=MetricSnapshot.horizon)
    found = await db.scalars(
        select(MetricSnapshot)
        .where(
            MetricSnapshot.workspace_id == workspace_id,
            MetricSnapshot.post_variant_id.in_(variant_ids),
        )
        .ext(distinct_on(MetricSnapshot.post_variant_id))
        .order_by(MetricSnapshot.post_variant_id, order.desc())
    )
    return {s.post_variant_id: s for s in found}


async def post_cost(db: AsyncSession, workspace_id: uuid.UUID, post_id: uuid.UUID) -> Decimal:
    """FR-L6: every provider call made for the post: writing, checking and rewriting it."""
    total: Decimal = (
        await db.execute(
            select(func.coalesce(func.sum(UsageRecord.cost_usd), 0))
            .join(Post, Post.slot_id == UsageRecord.slot_id)
            .where(
                Post.id == post_id,
                Post.workspace_id == workspace_id,
                UsageRecord.workspace_id == workspace_id,
            )
        )
    ).scalar_one()
    return total


async def overview(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    brand_id: uuid.UUID,
    from_: date | None,
    to: date | None,
    platform: Platform | None = None,
) -> dict[str, Any]:
    """Posts that went live in the window (by publish time) and their latest snapshots; link
    clicks by click time, from links.brand_clicks, whose checks and window this reuses."""
    clicks = await links.brand_clicks(db, workspace_id, brand_id, from_, to, platform)
    tz = calendar.zone(clicks["timezone"])
    start = calendar.to_utc(clicks["from"], "00:00", tz)
    end = calendar.to_utc(clicks["to"], "00:00", tz)
    live = (
        await db.execute(
            select(PublishAttempt.post_id, PublishAttempt.post_variant_id)
            .join(Post, Post.id == PublishAttempt.post_id)
            .where(
                Post.brand_id == brand_id,
                Post.workspace_id == workspace_id,
                PublishAttempt.workspace_id == workspace_id,
                PublishAttempt.finished_at >= start,
                PublishAttempt.finished_at < end,
                *_live(),
                *([] if platform is None else [PublishAttempt.platform == platform]),
            )
        )
    ).all()
    lasts = list((await latest_of(db, workspace_id, {v for _, v in live})).values())
    cost = await db.scalar(
        select(func.coalesce(func.sum(UsageRecord.cost_usd), 0)).where(
            UsageRecord.workspace_id == workspace_id,
            UsageRecord.slot_id.in_(select(Post.slot_id).where(Post.id.in_({p for p, _ in live}))),
        )
    )
    return {
        "brand_id": clicks["brand_id"],
        "timezone": clicks["timezone"],
        "from": clicks["from"],
        "to": clicks["to"],
        "posts_published": len({p for p, _ in live}),
        "impressions": _total(s.impressions for s in lasts),
        "reach": _total(s.reach for s in lasts),
        "engagements": _total(engagements(s) for s in lasts),
        "engagement_rate": pooled_rate(lasts),
        "link_clicks": clicks["total"],
        "cost_usd": cost,
    }
