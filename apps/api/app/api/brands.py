"""POST /v1/workspaces/{workspace_id}/brands: a brand from a website URL (FR-B1)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import AfterValidator, BaseModel, HttpUrl, UrlConstraints

from app.api.deps import Db, authorize
from app.core.permissions import Permission
from app.services import brands

router = APIRouter(
    prefix="/v1/workspaces",
    dependencies=[Depends(authorize(read=Permission.view, write=Permission.edit))],
)


def _fits_column(url: HttpUrl) -> HttpUrl:
    # Normalising (percent-encoding, the added "/") can lengthen the URL past the raw-input check.
    if len(str(url)) > 2048:
        raise ValueError("URL should have at most 2048 characters")
    return url


# An http(s) URL that fits a String(2048) column once normalised.
Url = Annotated[HttpUrl, UrlConstraints(max_length=2048), AfterValidator(_fits_column)]


class BrandFromUrlIn(BaseModel):
    url: Url


class BrandCreatedOut(BaseModel):
    brand_id: uuid.UUID
    job_id: uuid.UUID


@router.post("/{workspace_id}/brands", status_code=202)
async def create_brand(workspace_id: uuid.UUID, body: BrandFromUrlIn, db: Db) -> BrandCreatedOut:
    brand, job = await brands.create_from_url(db, workspace_id, str(body.url))
    return BrandCreatedOut(brand_id=brand.id, job_id=job.id)
