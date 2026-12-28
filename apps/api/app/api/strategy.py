"""A brand's strategy (FR-D1) under /v1/brands/{brand_id}/strategy, and its content pillars job
(FR-D2)."""

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.brand_profile import BrandAccess, brand_access
from app.api.deps import Db
from app.domain.strategy import StrategyIn, StrategyOut
from app.services.strategy import strategies

router = APIRouter(prefix="/v1/brands", dependencies=[Depends(brand_access)])


class PillarsJobOut(BaseModel):
    brand_id: uuid.UUID
    job_id: uuid.UUID


@router.get("/{brand_id}/strategy")
async def get_strategy(brand_id: uuid.UUID, db: Db, member: BrandAccess) -> StrategyOut:
    return await strategies.get(db, member.workspace_id, brand_id)


@router.put("/{brand_id}/strategy")
async def save_strategy(
    brand_id: uuid.UUID, body: StrategyIn, db: Db, member: BrandAccess
) -> StrategyOut:
    return await strategies.save(db, member.workspace_id, brand_id, body, member.user_id)


@router.post("/{brand_id}/strategy/pillars", status_code=202)
async def generate_pillars(brand_id: uuid.UUID, db: Db, member: BrandAccess) -> PillarsJobOut:
    job = await strategies.request_pillars(db, member.workspace_id, brand_id)
    return PillarsJobOut(brand_id=brand_id, job_id=job.id)
