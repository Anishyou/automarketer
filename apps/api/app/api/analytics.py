"""Analytics reads (FR-I2, FR-I3): a post's metrics per variant (/v1/posts/{post_id}/metrics) and
a brand's minimal overview (/v1/brands/{brand_id}/analytics/overview)."""

import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.api.brand_profile import BrandAccess, brand_access
from app.api.deps import Db
from app.api.publishing import Access, access
from app.domain.analytics import Horizon
from app.domain.strategy import Platform
from app.services import analytics

post_router = APIRouter(prefix="/v1/posts", dependencies=[Depends(access)])
brand_router = APIRouter(prefix="/v1/brands", dependencies=[Depends(brand_access)])


def _metric(what: str) -> str:
    return f"{what}, a count as the platform reports it; null when the platform gave no value."


class SnapshotOut(BaseModel):
    horizon: Horizon = Field(description="The pull horizon after publishing, e.g. 24h or 14d.")
    fetched_at: datetime = Field(description="When the metrics were fetched (UTC timestamp).")
    impressions: int | None = Field(description=_metric("Impressions"))
    reach: int | None = Field(description=_metric("Accounts reached"))
    likes: int | None = Field(description=_metric("Likes"))
    comments: int | None = Field(description=_metric("Comments"))
    shares: int | None = Field(description=_metric("Shares"))
    saves: int | None = Field(description=_metric("Saves"))
    clicks: int | None = Field(
        description="Link clicks as the platform counts them (not the short-link log), a count; "
        "null when the platform gave no value."
    )
    engagements: int | None = Field(
        description="likes + comments + shares + saves over the non-null values, a count; null "
        "when all four are null."
    )
    engagement_rate: float | None = Field(
        description="engagements / reach, a fraction rounded to 4 decimals (0.075 is 7.5%), "
        "uncapped; null when engagements or reach is null or reach is 0."
    )


class VariantMetricsOut(BaseModel):
    post_variant_id: uuid.UUID = Field(description="The variant's id.")
    platform: Platform = Field(description="The variant's platform.")
    measured: bool = Field(
        description="True when the variant went live on its platform (a succeeded attempt with a "
        "remote id, not an export), so its metrics are pulled."
    )
    published_at: datetime | None = Field(
        description="When the variant went live (UTC timestamp); null when it is not measured."
    )
    next_pull_at: datetime | None = Field(
        description="When the next horizon is due (UTC timestamp); null when the variant is not "
        "measured or every horizon is past."
    )
    latest: SnapshotOut | None = Field(
        description="The snapshot of the latest horizon pulled; null when none was pulled yet."
    )
    snapshots: list[SnapshotOut] = Field(
        description="Every snapshot pulled, in horizon order; empty when not measured."
    )


class PostMetricsOut(BaseModel):
    post_id: uuid.UUID = Field(description="The post's id.")
    variants: list[VariantMetricsOut] = Field(description="One entry per variant, by platform.")


class OverviewOut(BaseModel):
    brand_id: uuid.UUID = Field(description="The brand's id.")
    timezone: str = Field(description="The brand's IANA time zone, in which from and to are.")
    from_: date = Field(alias="from", description="The first local date of the window.")
    to: date = Field(description="The local date the window ends before (exclusive).")
    posts_published: int = Field(
        description="Posts with a variant that went live in the window (by publish time), a count."
    )
    impressions: int | None = Field(
        description="Impressions summed over the live variants' latest snapshots, a count; null "
        "when none has a value."
    )
    reach: int | None = Field(
        description="Reach summed over the live variants' latest snapshots, a count; it includes "
        "variants whose engagements are null; null when none has a value."
    )
    engagements: int | None = Field(
        description="Engagements summed over the live variants' latest snapshots, a count; it "
        "includes variants whose reach is null or 0; null when none has a value."
    )
    engagement_rate: float | None = Field(
        description="Σ engagements / Σ reach over only the latest snapshots with engagements and "
        "a reach above 0, a fraction rounded to 4 decimals; so it is not engagements / reach of "
        "this overview, which include the rest; null when no snapshot has both."
    )
    link_clicks: int = Field(
        description="Short-link clicks made in the window on any of the brand's posts, a count."
    )
    cost_usd: float = Field(
        description="What the AI providers charged for the posts of posts_published, in USD, "
        "whenever it was spent (FR-L6); divide it by posts_published or link_clicks."
    )


class PostCostOut(BaseModel):
    post_id: uuid.UUID = Field(description="The post's id.")
    cost_usd: float = Field(
        description="What the AI providers charged to write, check and rewrite the post, in USD."
    )


@post_router.get("/{post_id}/metrics")
async def post_metrics(post_id: uuid.UUID, db: Db, member: Access) -> PostMetricsOut:
    body = await analytics.post_metrics(db, member.workspace_id, post_id)
    return PostMetricsOut.model_validate(body)


@post_router.get("/{post_id}/cost")
async def post_cost(post_id: uuid.UUID, db: Db, member: Access) -> PostCostOut:
    cost = await analytics.post_cost(db, member.workspace_id, post_id)
    return PostCostOut(post_id=post_id, cost_usd=float(cost))


@brand_router.get("/{brand_id}/analytics/overview")
async def overview(
    brand_id: uuid.UUID,
    db: Db,
    member: BrandAccess,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> OverviewOut:
    body = await analytics.overview(db, member.workspace_id, brand_id, from_, to)
    return OverviewOut.model_validate(body)
