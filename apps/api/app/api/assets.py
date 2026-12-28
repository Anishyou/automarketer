"""Assets (FR-C1..C5): upload and crawled import under /v1/brands/{brand_id}/assets; read, edit,
soft delete, restore and signed URL under /v1/assets/{asset_id}."""

import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.api.brands import Url
from app.api.deps import Db, authorize
from app.api.validation import CONTROL, refuse
from app.core.permissions import Permission
from app.core.safe_http import SafeHttpClient
from app.domain.accounts import Membership
from app.domain.assets import Asset
from app.domain.brands import Brand
from app.providers.storage.base import Storage
from app.providers.storage.keys import CONTENT_TYPES
from app.services import asset_ai, asset_media, assets
from app.services.asset_ai import Area
from app.services.assets import AssetView

brand_access = authorize(read=Permission.view, write=Permission.edit, resource=Brand)
access = authorize(read=Permission.view, write=Permission.edit, resource=Asset)
# The same callables as the router dependencies, so FastAPI runs each once.
BrandAccess = Annotated[Membership, Depends(brand_access)]
Access = Annotated[Membership, Depends(access)]

brand_router = APIRouter(prefix="/v1/brands", dependencies=[Depends(brand_access)])
router = APIRouter(prefix="/v1/assets", dependencies=[Depends(access)])


async def get_http_client() -> AsyncIterator[SafeHttpClient]:
    async with SafeHttpClient(max_bytes=asset_media.MAX_IMAGE_BYTES) as client:
        yield client


def get_storage(request: Request) -> Storage:
    storage: Storage = request.app.state.storage
    return storage


Http = Annotated[SafeHttpClient, Depends(get_http_client)]
Store = Annotated[Storage, Depends(get_storage)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class Focal(BaseModel):
    x: float
    y: float


class DerivedOut(BaseModel):
    id: uuid.UUID
    variant: str
    content_type: str
    width: int | None
    height: int | None
    size_bytes: int


class AssetOut(BaseModel):
    """Never the storage key."""

    id: uuid.UUID
    brand_id: uuid.UUID
    parent_id: uuid.UUID | None
    version_of: uuid.UUID | None  # the photo this AI version was made from
    variant: str
    type: str
    source: str
    name: str
    content_type: str
    size_bytes: int
    width: int | None
    height: int | None
    colours: list[str]
    focal: Focal | None
    tags: list[str]
    alt_text: str
    origin_url: str | None
    rights_confirmed_at: datetime | None
    rights_confirmed_by: uuid.UUID | None
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    derived: list[DerivedOut]

    @classmethod
    def of(cls, view: AssetView) -> "AssetOut":
        a = view.asset
        derived = [
            DerivedOut(
                id=d.id,
                variant=d.variant,
                content_type=CONTENT_TYPES[d.ext],
                width=d.width,
                height=d.height,
                size_bytes=d.size_bytes,
            )
            for d in view.derived
        ]
        focal = None if a.focal_x is None or a.focal_y is None else Focal(x=a.focal_x, y=a.focal_y)
        return cls(
            id=a.id,
            brand_id=a.brand_id,
            parent_id=a.parent_id,
            version_of=a.version_of,
            variant=a.variant,
            type=a.type,
            source=a.source,
            name=a.name,
            content_type=CONTENT_TYPES[a.ext],
            size_bytes=a.size_bytes,
            width=a.width,
            height=a.height,
            colours=a.colours,
            focal=focal,
            tags=a.tags,
            alt_text=a.alt_text,
            origin_url=a.origin_url,
            rights_confirmed_at=a.rights_confirmed_at,
            rights_confirmed_by=a.rights_confirmed_by,
            created_by=a.created_by,
            created_at=a.created_at,
            updated_at=a.updated_at,
            derived=derived,
        )


class AssetPage(BaseModel):
    items: list[AssetOut]
    next_cursor: uuid.UUID | None


class CrawledIn(BaseModel):
    url: Url
    rights_confirmed: bool = False  # not required: a missing confirmation gets its own error
    logo: bool = False


class AssetPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tags: Annotated[list[Tag], Field(max_length=20)] | None = None
    alt_text: Annotated[str, Field(max_length=1000)] | None = None


class ImproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=3, max_length=500),
        refuse(CONTROL),
    ]
    area: Area | None = None  # None: anywhere in the photo


class ImproveOut(BaseModel):
    asset_id: uuid.UUID
    job_id: uuid.UUID


class SignedUrlOut(BaseModel):
    url: str
    expires_at: datetime


@brand_router.post("/{brand_id}/assets", status_code=201)
async def upload_asset(
    brand_id: uuid.UUID,
    db: Db,
    member: BrandAccess,
    storage: Store,
    file: Annotated[UploadFile, File()],
    logo: Annotated[bool, Form()] = False,
) -> AssetOut:
    # shortcut: whole files in memory for Storage.put(bytes), up to 500 MiB; stream when video
    # assets ship.
    data = await file.read(asset_media.MAX_VIDEO_BYTES + 1)
    view = await assets.upload(
        db,
        storage,
        member.workspace_id,
        brand_id,
        member.user_id,
        data,
        file.filename or "",
        logo=logo,
    )
    return AssetOut.of(view)


@brand_router.post("/{brand_id}/assets/crawled", status_code=201)
async def import_crawled_asset(
    brand_id: uuid.UUID, body: CrawledIn, db: Db, member: BrandAccess, storage: Store, http: Http
) -> AssetOut:
    view = await assets.import_crawled(
        db,
        storage,
        http,
        member.workspace_id,
        brand_id,
        member.user_id,
        str(body.url),
        rights_confirmed=body.rights_confirmed,
        logo=body.logo,
    )
    return AssetOut.of(view)


@brand_router.get("/{brand_id}/assets")
async def list_assets(
    brand_id: uuid.UUID,
    db: Db,
    member: BrandAccess,
    # An empty cursor (the first page) means none.
    cursor: Annotated[uuid.UUID | None, BeforeValidator(lambda v: v or None)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AssetPage:
    views, next_cursor = await assets.list_for_brand(
        db, member.workspace_id, brand_id, cursor, limit
    )
    return AssetPage(items=[AssetOut.of(v) for v in views], next_cursor=next_cursor)


@router.get("/{asset_id}")
async def get_asset(asset_id: uuid.UUID, db: Db, member: Access) -> AssetOut:
    return AssetOut.of(await assets.get(db, asset_id, member.workspace_id))


@router.patch("/{asset_id}")
async def edit_asset(asset_id: uuid.UUID, body: AssetPatch, db: Db, member: Access) -> AssetOut:
    view = await assets.edit(
        db, asset_id, member.workspace_id, tags=body.tags, alt_text=body.alt_text
    )
    return AssetOut.of(view)


@router.delete("/{asset_id}", status_code=204, response_class=Response)
async def delete_asset(asset_id: uuid.UUID, db: Db, member: Access) -> None:
    await assets.delete(db, asset_id, member.workspace_id)


@router.post("/{asset_id}/restore")
async def restore_asset(asset_id: uuid.UUID, db: Db, member: Access) -> AssetOut:
    return AssetOut.of(await assets.restore(db, asset_id, member.workspace_id))


@router.post("/{asset_id}/improve", status_code=202)
async def improve_asset(asset_id: uuid.UUID, body: ImproveIn, db: Db, member: Access) -> ImproveOut:
    """The finished job's result names the new version: `{"outcome": "improved", "asset_id"}`."""
    job = await asset_ai.request_improve(
        db, member.workspace_id, member.user_id, asset_id, body.instruction, body.area
    )
    return ImproveOut(asset_id=asset_id, job_id=job.id)


@router.get("/{asset_id}/url")
async def asset_url(asset_id: uuid.UUID, db: Db, member: Access, storage: Store) -> SignedUrlOut:
    url, expires_at = await assets.signed_url(db, storage, asset_id, member.workspace_id)
    return SignedUrlOut(url=url, expires_at=expires_at)
