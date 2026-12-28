"""POST /v1/workspaces/{workspace_id}/brands: a brand from a website URL (FR-B1), and
/brands/manual: a brand without one (FR-B7). PATCH /v1/brands/{brand_id}: its time zone (FR-H7),
the country and region whose holidays its calendar uses (FR-D6), its approval email's cadence
and quiet hours (FR-G6), and whether its image posts get the brand-colour band (FR-E4).
GET /v1/workspaces/{workspace_id}/brands: the brand list with each card's summary (FR-M1)."""

import uuid
from datetime import datetime, time
from typing import Annotated, Self, cast

import holidays
from fastapi import APIRouter, Depends, Query, Request
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    HttpUrl,
    StrictBool,
    StringConstraints,
    UrlConstraints,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from app.api.brand_profile import BrandAccess, brand_access
from app.api.deps import Db, authorize
from app.api.validation import CONTROL, TEXT_CONTROL, ZoneName, refuse
from app.core.permissions import Permission
from app.domain.brands import Brand, Digest
from app.domain.social_accounts import SocialPlatform
from app.domain.strategy import Platform
from app.providers.storage.base import Storage
from app.services import brands

router = APIRouter(
    prefix="/v1/workspaces",
    dependencies=[Depends(authorize(read=Permission.view, write=Permission.edit))],
)
brand_router = APIRouter(prefix="/v1/brands", dependencies=[Depends(brand_access)])


# Its own, because app.api.assets imports Url from here.
def get_storage(request: Request) -> Storage:
    storage: Storage = request.app.state.storage
    return storage


Store = Annotated[Storage, Depends(get_storage)]


def _fits_column(url: HttpUrl) -> HttpUrl:
    # Normalising (percent-encoding, the added "/") can lengthen the URL past the raw-input check.
    if len(str(url)) > 2048:
        raise ValueError("URL should have at most 2048 characters")
    return url


# An http(s) URL that fits a String(2048) column once normalised.
Url = Annotated[HttpUrl, UrlConstraints(max_length=2048), AfterValidator(_fits_column)]


class BrandFromUrlIn(BaseModel):
    url: Url


class BrandManualIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
        refuse(CONTROL),
    ]
    description: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=1000),
        refuse(TEXT_CONTROL),
    ]
    vertical: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]


def _holiday_country(code: str) -> str:
    if code not in holidays.list_supported_countries():
        raise ValueError("must be a country with a public holiday calendar")
    return code


HHMM = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class QuietHours(BaseModel):
    """Brand-local [start, end); end before start wraps past midnight."""

    model_config = ConfigDict(extra="forbid")

    start: HHMM
    end: HHMM

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.start == self.end:
            raise ValueError("start and end must differ")
        return self


VOICE_EXAMPLE_MAX = 1000


class BrandSettingsIn(BaseModel):
    """Every key is optional. country and region are set together: country alone clears the
    region, and country null clears both. quiet_hours null and voice_example null clear them."""

    model_config = ConfigDict(extra="forbid")

    timezone: ZoneName | SkipJsonSchema[None] = None
    digest: Digest | SkipJsonSchema[None] = None
    quiet_hours: QuietHours | None = None
    country: (
        Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$"), AfterValidator(_holiday_country)]
        | None
    ) = None
    region: str | None = None
    brand_bar: StrictBool | SkipJsonSchema[None] = None
    voice_example: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, min_length=1, max_length=VOICE_EXAMPLE_MAX),
            refuse(TEXT_CONTROL),
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if "timezone" in self.model_fields_set and self.timezone is None:
            raise ValueError("timezone must not be null")
        if "digest" in self.model_fields_set and self.digest is None:
            raise ValueError("digest must not be null")
        if "brand_bar" in self.model_fields_set and self.brand_bar is None:
            raise ValueError("brand_bar must not be null")
        if "region" in self.model_fields_set and "country" not in self.model_fields_set:
            raise ValueError("region needs country")
        regions = holidays.list_supported_countries().get(self.country or "", [])
        if self.region is not None and self.region not in regions:
            raise ValueError("region must be a subdivision of country")
        return self


class BrandOut(BaseModel):
    id: uuid.UUID
    website_url: str | None
    timezone: str
    country: str | None
    region: str | None
    digest: Digest
    quiet_hours: QuietHours | None
    brand_bar: bool
    voice_example: str | None


class BrandCreatedOut(BaseModel):
    brand_id: uuid.UUID
    job_id: uuid.UUID


class NextPostOut(BaseModel):
    starts_at: datetime
    platform: Platform


class BrandSummaryOut(BaseModel):
    """Profile fields are null until the brand has a saved profile; covers are signed URLs."""

    id: uuid.UUID
    website_url: str | None
    timezone: str
    name: str | None
    vertical: str | None
    colour: str | None
    next_post: NextPostOut | None
    needs_review: int
    accounts: list[SocialPlatform]
    covers: list[str]


class BrandListOut(BaseModel):
    items: list[BrandSummaryOut]
    next_cursor: uuid.UUID | None


@router.get("/{workspace_id}/brands")
async def list_brands(
    workspace_id: uuid.UUID,
    db: Db,
    storage: Store,
    # An empty cursor (the first page) means none.
    cursor: Annotated[uuid.UUID | None, BeforeValidator(lambda v: v or None)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> BrandListOut:
    items, next_cursor = await brands.list_for_workspace(db, storage, workspace_id, cursor, limit)
    return BrandListOut(
        items=[BrandSummaryOut.model_validate(i, from_attributes=True) for i in items],
        next_cursor=next_cursor,
    )


@router.post("/{workspace_id}/brands", status_code=202)
async def create_brand(workspace_id: uuid.UUID, body: BrandFromUrlIn, db: Db) -> BrandCreatedOut:
    brand, job = await brands.create_from_url(db, workspace_id, str(body.url))
    return BrandCreatedOut(brand_id=brand.id, job_id=job.id)


@router.post("/{workspace_id}/brands/manual", status_code=202)
async def create_manual_brand(
    workspace_id: uuid.UUID, body: BrandManualIn, db: Db
) -> BrandCreatedOut:
    brand, job = await brands.create_manual(db, workspace_id, **body.model_dump())
    return BrandCreatedOut(brand_id=brand.id, job_id=job.id)


def _brand(brand: Brand) -> BrandOut:
    start, end = brand.quiet_start, brand.quiet_end
    return BrandOut(
        id=brand.id,
        website_url=brand.website_url,
        timezone=brand.timezone,
        country=brand.country,
        region=brand.region,
        digest=cast(Digest, brand.digest),
        quiet_hours=None
        if start is None or end is None
        else QuietHours(start=f"{start:%H:%M}", end=f"{end:%H:%M}"),
        brand_bar=brand.brand_bar,
        voice_example=brand.voice_example,
    )


@brand_router.get("/{brand_id}")
async def get_brand(brand_id: uuid.UUID, db: Db, member: BrandAccess) -> BrandOut:
    return _brand(await brands.get(db, member.workspace_id, brand_id))


@brand_router.patch("/{brand_id}")
async def update_brand(
    brand_id: uuid.UUID, body: BrandSettingsIn, db: Db, member: BrandAccess
) -> BrandOut:
    changes = body.model_dump(exclude_unset=True)
    if "country" in changes:
        changes.setdefault("region", None)
    if "quiet_hours" in changes:
        quiet = changes.pop("quiet_hours")
        changes["quiet_start"] = time.fromisoformat(quiet["start"]) if quiet else None
        changes["quiet_end"] = time.fromisoformat(quiet["end"]) if quiet else None
    brand = await brands.update_settings(db, member.workspace_id, brand_id, changes)
    return _brand(brand)
