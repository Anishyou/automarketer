"""The brand profile (FR-B5) under /v1/brands/{brand_id}: versions, edits, the re-crawl draft and
the re-crawl that makes one."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from app.api.deps import Db, authorize
from app.core.permissions import Permission
from app.domain.accounts import Membership
from app.domain.brands import Brand, BrandProfile, BrandProfileVersion
from app.services import brand_profile, brands

brand_access = authorize(read=Permission.view, write=Permission.edit, resource=Brand)
# The same callable as the router dependency, so FastAPI runs it once.
BrandAccess = Annotated[Membership, Depends(brand_access)]

router = APIRouter(prefix="/v1/brands", dependencies=[Depends(brand_access)])


class VersionSummaryOut(BaseModel):
    version: int
    created_at: datetime
    created_by: uuid.UUID | None
    note: str | None


class ProfileVersionOut(BaseModel):
    version: int | None  # None for the draft
    created_at: datetime
    created_by: uuid.UUID | None
    note: str | None
    job_id: uuid.UUID | None
    fields: BrandProfile
    edited: list[str]

    @classmethod
    def of(cls, row: BrandProfileVersion) -> "ProfileVersionOut":
        return cls(
            version=row.version,
            created_at=row.created_at,
            created_by=row.created_by,
            note=row.note,
            job_id=row.job_id,
            fields=BrandProfile.model_validate(row.fields),
            edited=row.edited,
        )


class ProfilePatch(BaseModel):
    base_version: int
    note: Annotated[str, Field(max_length=200)] | None = None
    fields: dict[str, Any]  # field name -> new value, checked against the merged profile


class RecrawlOut(BaseModel):
    brand_id: uuid.UUID
    job_id: uuid.UUID


@router.get("/{brand_id}/profile")
async def get_profile(
    brand_id: uuid.UUID, db: Db, member: BrandAccess, version: int | None = None
) -> ProfileVersionOut:
    row = await brand_profile.get(db, member.workspace_id, brand_id, version)
    return ProfileVersionOut.of(row)


@router.get("/{brand_id}/profile/versions")
async def list_profile_versions(
    brand_id: uuid.UUID,
    db: Db,
    member: BrandAccess,
    before: Annotated[int | None, Query(ge=1, le=2**31 - 1)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> list[VersionSummaryOut]:
    """Newest first; `before` is the last version of the page before this one."""
    rows = await brand_profile.list_versions(
        db, member.workspace_id, brand_id, before=before, limit=limit
    )
    return [VersionSummaryOut.model_validate(r, from_attributes=True) for r in rows]


@router.patch("/{brand_id}/profile")
async def edit_profile(
    brand_id: uuid.UUID, body: ProfilePatch, db: Db, member: BrandAccess
) -> ProfileVersionOut:
    row = await brand_profile.edit(
        db,
        member.workspace_id,
        brand_id,
        member.user_id,
        base_version=body.base_version,
        note=body.note,
        values=body.fields,
    )
    return ProfileVersionOut.of(row)


@router.get("/{brand_id}/profile/draft")
async def get_profile_draft(brand_id: uuid.UUID, db: Db, member: BrandAccess) -> ProfileVersionOut:
    return ProfileVersionOut.of(await brand_profile.get_draft(db, member.workspace_id, brand_id))


@router.post("/{brand_id}/profile/draft/accept")
async def accept_profile_draft(
    brand_id: uuid.UUID, db: Db, member: BrandAccess
) -> ProfileVersionOut:
    row = await brand_profile.accept_draft(db, member.workspace_id, brand_id, member.user_id)
    return ProfileVersionOut.of(row)


@router.delete("/{brand_id}/profile/draft", status_code=204, response_class=Response)
async def discard_profile_draft(brand_id: uuid.UUID, db: Db, member: BrandAccess) -> None:
    await brand_profile.discard_draft(db, member.workspace_id, brand_id)


@router.post("/{brand_id}/recrawl", status_code=202)
async def recrawl_brand(brand_id: uuid.UUID, db: Db, member: BrandAccess) -> RecrawlOut:
    job = await brands.recrawl(db, member.workspace_id, brand_id)
    return RecrawlOut(brand_id=brand_id, job_id=job.id)
