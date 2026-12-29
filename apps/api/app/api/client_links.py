"""Client review links (FR-G5): the team's list under /v1/brands/{brand_id}/client-links and
/v1/client-links/{client_link_id}, and the client's public page under /v1/client-reviews/{token},
where the signed token is the credential."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.api.approval_links import ApprovalPostOut
from app.api.assets import Store
from app.api.deps import Db, authorize
from app.api.posts import CommentOut
from app.api.review import Version, _not_blank
from app.api.validation import CONTROL, TEXT_CONTROL, refuse
from app.core.permissions import Permission
from app.domain.accounts import Membership
from app.domain.brands import Brand
from app.domain.client_links import NAME_MAX, ClientLink
from app.services import client_links

# A link lets someone else approve, so only a signed-in person who may approve makes or sees one.
brand_access = authorize(
    read=Permission.edit, write=Permission.edit, resource=Brand, allow_keys=False
)
access = authorize(
    read=Permission.edit, write=Permission.edit, resource=ClientLink, allow_keys=False
)

brand_router = APIRouter(
    prefix="/v1/brands/{brand_id}/client-links", dependencies=[Depends(brand_access)]
)
router = APIRouter(prefix="/v1/client-links", dependencies=[Depends(access)])
public_router = APIRouter(prefix="/v1/client-reviews/{token}")


class ClientLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX),
        refuse(CONTROL),
    ]
    days: Annotated[int, Field(ge=1, le=90)] = 30


class ClientLinkOut(BaseModel):
    id: uuid.UUID
    name: str
    url: str
    created_at: datetime
    expires_at: datetime
    last_opened_at: datetime | None


class ClientLinksOut(BaseModel):
    items: list[ClientLinkOut]


class ClientPostOut(ApprovalPostOut):
    id: uuid.UUID
    version: int
    approved: bool
    can_approve: bool
    comments: list[CommentOut]


class ClientReviewOut(BaseModel):
    name: str  # who the link is for
    brand: str
    timezone: str
    expires_at: datetime
    posts: list[ClientPostOut]


class ClientApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: Version


class CommentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: Version
    body: Annotated[
        str,
        Field(max_length=1000),
        refuse(TEXT_CONTROL),
        AfterValidator(_not_blank),
    ]


def _out(link: ClientLink) -> ClientLinkOut:
    return ClientLinkOut(
        id=link.id,
        name=link.name,
        url=client_links.url(link),
        created_at=link.created_at,
        expires_at=link.expires_at,
        last_opened_at=link.last_opened_at,
    )


@brand_router.get("")
async def list_client_links(brand_id: uuid.UUID, db: Db) -> ClientLinksOut:
    return ClientLinksOut(items=[_out(link) for link in await client_links.list_all(db, brand_id)])


@brand_router.post("", status_code=201)
async def create_client_link(
    brand_id: uuid.UUID,
    body: ClientLinkIn,
    db: Db,
    member: Annotated[Membership, Depends(brand_access)],
) -> ClientLinkOut:
    link = await client_links.create(
        db, member.workspace_id, brand_id, member.user_id, body.name, body.days
    )
    return _out(link)


@router.delete("/{client_link_id}", status_code=204)
async def remove_client_link(
    client_link_id: uuid.UUID, db: Db, member: Annotated[Membership, Depends(access)]
) -> None:
    await client_links.remove(db, client_link_id, member.user_id)


@public_router.get("")
async def read_client_review(token: str, db: Db, storage: Store) -> ClientReviewOut:
    return ClientReviewOut.model_validate(await client_links.show(db, storage, token))


@public_router.post("/posts/{post_id}/approve")
async def approve_as_client(
    token: str, post_id: uuid.UUID, body: ClientApproveIn, db: Db, storage: Store
) -> ClientPostOut:
    found = await client_links.approve(db, storage, token, post_id, body.base_version)
    return ClientPostOut.model_validate(found)


@public_router.post("/posts/{post_id}/comments", status_code=201)
async def comment_as_client(token: str, post_id: uuid.UUID, body: CommentIn, db: Db) -> CommentOut:
    said = await client_links.comment(db, token, post_id, body.base_version, body.body)
    return CommentOut.model_validate(said)
