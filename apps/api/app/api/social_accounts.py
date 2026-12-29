"""Social accounts (FR-H8, NFR-C1) under /v1/brands/{brand_id}/social-accounts: the list, the
hosted connect link and the sync after the member returns from the partner page."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict

from app.api.brand_profile import BrandAccess, brand_access
from app.api.deps import Db
from app.core.security import SecretBox
from app.core.settings import Settings, get_settings
from app.domain.strategy import Platform
from app.providers.aggregator import AggregatorClient
from app.services import social_accounts
from app.services.social_accounts import AccountStatus, AccountView, ReturnTo

router = APIRouter(prefix="/v1/brands", dependencies=[Depends(brand_access)])


def get_aggregator(request: Request) -> AggregatorClient:
    aggregator: AggregatorClient = request.app.state.aggregator
    return aggregator


def get_secret_box(request: Request) -> SecretBox:
    box: SecretBox = request.app.state.secret_box
    return box


Aggregator = Annotated[AggregatorClient, Depends(get_aggregator)]
Box = Annotated[SecretBox, Depends(get_secret_box)]
AppSettings = Annotated[Settings, Depends(get_settings)]


class ConnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    return_to: ReturnTo = "settings"


class ConnectOut(BaseModel):
    url: str  # the partner page; only ever in this response


class SocialAccountOut(BaseModel):
    platform: Platform
    status: AccountStatus
    handle: str | None
    connected_at: datetime | None


class SocialAccountsOut(BaseModel):
    items: list[SocialAccountOut]

    @classmethod
    def of(cls, views: list[AccountView]) -> "SocialAccountsOut":
        return cls(items=[SocialAccountOut.model_validate(v, from_attributes=True) for v in views])


@router.get("/{brand_id}/social-accounts")
async def list_social_accounts(brand_id: uuid.UUID, db: Db) -> SocialAccountsOut:
    return SocialAccountsOut.of(await social_accounts.list_accounts(db, brand_id))


@router.post("/{brand_id}/social-accounts/connect")
async def connect_social_accounts(
    brand_id: uuid.UUID,
    db: Db,
    member: BrandAccess,
    aggregator: Aggregator,
    box: Box,
    settings: AppSettings,
    body: ConnectIn | None = None,
) -> ConnectOut:
    return_to = (body or ConnectIn()).return_to
    url = await social_accounts.connect(db, aggregator, box, settings, member, brand_id, return_to)
    return ConnectOut(url=url)


@router.post("/{brand_id}/social-accounts/sync")
async def sync_social_accounts(
    brand_id: uuid.UUID, db: Db, aggregator: Aggregator, box: Box
) -> SocialAccountsOut:
    return SocialAccountsOut.of(await social_accounts.sync(db, aggregator, box, brand_id))
