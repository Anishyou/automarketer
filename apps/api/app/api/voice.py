"""A brand's voice (FR-N3): GET /v1/brands/{brand_id}/voice, POST …/voice/import, and
PATCH /v1/voice-posts/{voice_post_id} to leave a post out of the next import."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from app.api.deps import Db, authorize
from app.core.permissions import Permission
from app.domain.accounts import Membership
from app.domain.brands import Brand
from app.domain.voice import VoicePost, VoiceReading
from app.services import brand_profile, social_accounts, voice

brand_access = authorize(read=Permission.view, write=Permission.edit, resource=Brand)
post_access = authorize(read=Permission.view, write=Permission.edit, resource=VoicePost)
BrandAccess = Annotated[Membership, Depends(brand_access)]

router = APIRouter(prefix="/v1/brands/{brand_id}/voice", dependencies=[Depends(brand_access)])
post_router = APIRouter(prefix="/v1/voice-posts", dependencies=[Depends(post_access)])


class VoicePostOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    caption: str
    url: str | None
    media_type: str | None
    posted_at: datetime | None
    likes: int | None
    comments: int | None
    excluded: bool


class VoiceOut(BaseModel):
    connected: bool  # its Instagram, so an import can run
    job_id: uuid.UUID | None  # the import that is queued or running
    learned_at: datetime | None  # null before the first import that found enough posts
    reading: VoiceReading | None
    examples: list[uuid.UUID]  # the posts that writing gets as examples, best first
    posts: list[VoicePostOut]  # newest first


class VoiceImportOut(BaseModel):
    brand_id: uuid.UUID
    job_id: uuid.UUID


class VoicePostPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    excluded: bool


@router.get("")
async def get_voice(brand_id: uuid.UUID, db: Db, member: BrandAccess) -> VoiceOut:
    row = await voice.profile(db, member.workspace_id, brand_id)
    posts = await voice.posts(db, member.workspace_id, brand_id)
    job = await brand_profile.pending_job(db, member.workspace_id, brand_id, voice.TYPE)
    key = await social_accounts.publish_key(db, brand_id, "instagram")
    return VoiceOut(
        connected=key is not None,
        job_id=job and job.id,
        learned_at=row and row.learned_at,
        reading=VoiceReading.model_validate(row.reading) if row else None,
        examples=[p.id for p in voice.examples(posts)] if row else [],
        posts=[VoicePostOut.model_validate(p) for p in posts],
    )


@router.post("/import", status_code=202)
async def import_voice(brand_id: uuid.UUID, db: Db, member: BrandAccess) -> VoiceImportOut:
    job = await voice.request(db, member.workspace_id, brand_id)
    return VoiceImportOut(brand_id=brand_id, job_id=job.id)


@post_router.patch("/{voice_post_id}")
async def edit_voice_post(voice_post_id: uuid.UUID, body: VoicePostPatch, db: Db) -> VoicePostOut:
    return VoicePostOut.model_validate(await voice.set_excluded(db, voice_post_id, body.excluded))
