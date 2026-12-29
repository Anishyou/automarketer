"""Analytics reads (FR-I2, FR-I3, FR-I6): a post's metrics per variant (/v1/posts/{post_id}/metrics)
and, under /v1/brands/{brand_id}/analytics, the overview, breakdown, top posts and CSV."""

import uuid
from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from app.api.assets import Store
from app.api.brand_profile import BrandAccess, brand_access
from app.api.deps import Db
from app.api.publishing import Access, access
from app.domain.analytics import Horizon
from app.domain.strategy import Platform
from app.services import analytics, insights
from app.services.strategy.calendar import Format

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


From = Annotated[
    date | None, Query(alias="from", description="The first local date; by default 27 days ago.")
]
To = Annotated[
    date | None,
    Query(description="The local date the window ends before; by default tomorrow."),
]
OnPlatform = Annotated[
    Platform | None, Query(description="Only this platform; by default all of them.")
]


@brand_router.get("/{brand_id}/analytics/overview")
async def overview(
    brand_id: uuid.UUID,
    db: Db,
    member: BrandAccess,
    from_: From = None,
    to: To = None,
    platform: OnPlatform = None,
) -> OverviewOut:
    body = await analytics.overview(db, member.workspace_id, brand_id, from_, to, platform)
    return OverviewOut.model_validate(body)


class _WindowOut(BaseModel):
    brand_id: uuid.UUID = Field(description="The brand's id.")
    timezone: str = Field(description="The brand's IANA time zone, in which from and to are.")
    from_: date = Field(alias="from", description="The first local date of the window.")
    to: date = Field(description="The local date the window ends before (exclusive).")
    platform: Platform | None = Field(description="The platform asked for; null for all of them.")


class _NumbersOut(BaseModel):
    reach: int | None = Field(
        description="Reach summed over the latest snapshots, a count; null when none has a value."
    )
    engagements: int | None = Field(
        description="Likes, comments, shares and saves summed over the latest snapshots, a count; "
        "null when none has a value."
    )
    saves: int | None = Field(
        description="Saves summed over the latest snapshots, a count; null when none has a value."
    )
    engagement_rate: float | None = Field(
        description="Σ engagements / Σ reach over the snapshots with both, a fraction rounded to 4 "
        "decimals; null when none has both."
    )


class _GroupOut(_NumbersOut):
    posts: int = Field(description="Posts that went live in the window, a count.")
    rated_posts: int = Field(
        description="Those with an engagement rate, a count; a value needs "
        f"{insights.MIN_POSTS} of them to be called the best."
    )


class TextGroupOut(_GroupOut):
    value: str = Field(description="The pillar.")


class FormatGroupOut(_GroupOut):
    value: Format = Field(description="What was published: image, carousel or video.")


class HourGroupOut(_GroupOut):
    value: int = Field(description="The local hour the posts went live in, 0 to 23.")


class DayOut(_NumbersOut):
    date: date
    posts: int = Field(description="Posts that went live on this local date, a count.")


class BreakdownOut(_WindowOut):
    best_pillar: str | None = Field(
        description="The pillar with the best engagement rate; null while fewer than two pillars "
        f"have {insights.MIN_POSTS} measured posts."
    )
    best_format: Format | None = Field(description="The best format, by the same rule.")
    best_hour: int | None = Field(description="The best local hour, by the same rule.")
    pillars: list[TextGroupOut] = Field(description="The best engagement rate first.")
    formats: list[FormatGroupOut] = Field(description="The best engagement rate first.")
    hours: list[HourGroupOut] = Field(description="The best engagement rate first.")
    days: list[DayOut] = Field(
        description="Every local date of the window: the numbers so far of the posts that went "
        "live on it, not what happened on that day."
    )


class TopPostOut(_NumbersOut):
    post_id: uuid.UUID
    platform: Platform
    published_at: datetime = Field(description="When it went live (UTC timestamp).")
    url: str | None = Field(description="The live post; null when unknown or since removed.")
    text: str = Field(description="The caption, without its hashtags.")
    image_url: str | None = Field(
        description="A signed thumbnail that works for 15 minutes; null without a photo."
    )
    alt_text: str
    pillar: str
    format: Format
    idea: str = Field(description="The calendar idea the post was written from.")
    image_prompt: str | None = Field(
        description="The prompt its AI image was made with; null for a real photo."
    )
    link_clicks: int = Field(description="Short-link clicks so far, a count.")
    cost_usd: float = Field(description="What the AI providers charged for the post, in USD.")


class TopPostsOut(_WindowOut):
    items: list[TopPostOut] = Field(
        description=f"Up to {insights.TOP} posts that went live in the window, the most "
        "engagements first; posts without a value yet are left out."
    )


@brand_router.get("/{brand_id}/analytics/breakdown")
async def breakdown(
    brand_id: uuid.UUID,
    db: Db,
    member: BrandAccess,
    from_: From = None,
    to: To = None,
    platform: OnPlatform = None,
) -> BreakdownOut:
    body = await insights.breakdown(db, member.workspace_id, brand_id, from_, to, platform)
    return BreakdownOut.model_validate(body)


@brand_router.get("/{brand_id}/analytics/top-posts")
async def top_posts(
    brand_id: uuid.UUID,
    db: Db,
    storage: Store,
    member: BrandAccess,
    from_: From = None,
    to: To = None,
    platform: OnPlatform = None,
) -> TopPostsOut:
    body = await insights.top_posts(db, storage, member.workspace_id, brand_id, from_, to, platform)
    return TopPostsOut.model_validate(body)


@brand_router.get(
    "/{brand_id}/analytics/posts.csv",
    response_class=Response,
    responses={
        200: {
            "description": "One row per post and platform that went out in the window, with its "
            "latest metrics, link clicks and cost.",
            "content": {"text/csv": {"schema": {"type": "string"}}},
        }
    },
)
async def posts_csv(
    brand_id: uuid.UUID,
    db: Db,
    member: BrandAccess,
    from_: From = None,
    to: To = None,
    platform: OnPlatform = None,
) -> Response:
    w, body = await insights.posts_csv(db, member.workspace_id, brand_id, from_, to, platform)
    name = f"posts-{w.from_}-to-{w.to - timedelta(days=1)}.csv"
    return Response(
        body,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )
