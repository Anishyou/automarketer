"""Short links (FR-I7): the public redirect /l/{code}, and the clicks of a post
(/v1/posts/{post_id}/clicks) and of a brand (/v1/brands/{brand_id}/clicks)."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from app.api.brand_profile import BrandAccess, brand_access
from app.api.deps import Db
from app.api.publishing import Access, access
from app.domain.strategy import Platform
from app.services import links

# Public: the 64-bit code is the key, and a found code only ever redirects to its stored target.
router = APIRouter()
post_router = APIRouter(prefix="/v1/posts", dependencies=[Depends(access)])
brand_router = APIRouter(prefix="/v1/brands", dependencies=[Depends(brand_access)])


class PlatformLinksOut(BaseModel):
    platform: Platform
    links: int  # 0: nothing in this variant was tracked
    clicks: int


class PostClicksOut(BaseModel):
    post_id: uuid.UUID
    total: int
    platforms: list[PlatformLinksOut]


class PlatformClicksOut(BaseModel):
    platform: Platform
    clicks: int


class PostCountOut(BaseModel):
    post_id: uuid.UUID
    clicks: int


class BrandClicksOut(BaseModel):
    brand_id: uuid.UUID
    timezone: str
    from_: date = Field(alias="from")  # local dates in `timezone`, `to` exclusive
    to: date
    total: int
    platforms: list[PlatformClicksOut]
    posts: list[PostCountOut]  # the top 10 by clicks, then post_id


@router.get("/l/{code}", status_code=302, response_class=RedirectResponse)
async def follow(code: str, request: Request, db: Db) -> Response:
    # client is None only off a TCP socket (e.g. a unix socket); those share one bucket.
    ip = request.client.host if request.client else "unknown"
    headers = request.headers
    target = await links.follow(db, code, ip, headers.get("user-agent"), headers.get("referer"))
    # Not RedirectResponse: it re-quotes the URL, and Location must be the stored target as is.
    return Response(status_code=302, headers={"Location": target, "Cache-Control": "no-store"})


@post_router.get("/{post_id}/clicks")
async def post_clicks(post_id: uuid.UUID, db: Db, member: Access) -> PostClicksOut:
    platforms = await links.post_clicks(db, member.workspace_id, post_id)
    return PostClicksOut.model_validate(
        {"post_id": post_id, "total": sum(p["clicks"] for p in platforms), "platforms": platforms}
    )


@brand_router.get("/{brand_id}/clicks")
async def brand_clicks(
    brand_id: uuid.UUID,
    db: Db,
    member: BrandAccess,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> BrandClicksOut:
    body = await links.brand_clicks(db, member.workspace_id, brand_id, from_, to)
    return BrandClicksOut.model_validate(body)
