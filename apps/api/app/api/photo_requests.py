"""Photo requests (FR-N1): create under /v1/brands/{brand_id}/photo-requests (editors); the
public read, PIN check and upload under /v1/photo-requests/{token}, where the token is the key."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Self

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator

from app.api.assets import BrandAccess, Store, brand_access
from app.api.deps import Db
from app.api.whatsapp import Messenger, Phone
from app.domain.accounts import normalize_email
from app.providers.email.base import EmailProvider
from app.services import asset_media, photo_requests
from app.services.photo_requests import MAX_FILES

brand_router = APIRouter(prefix="/v1/brands", dependencies=[Depends(brand_access)])
# Public: the unguessable token in the path is the credential.
router = APIRouter(prefix="/v1/photo-requests")

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def get_email(request: Request) -> EmailProvider:
    email: EmailProvider = request.app.state.email
    return email


def _no_control(value: str) -> str:
    # The name goes into the email subject: no header injection.
    if _CONTROL.search(value):
        raise ValueError("must not contain control characters")
    return value


Mailer = Annotated[EmailProvider, Depends(get_email)]
BrandName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120),
    AfterValidator(_no_control),
]
Pin = Annotated[str, Field(max_length=16)]


class PhotoRequestIn(BaseModel):
    """`email` or `phone` (on WhatsApp), not both."""

    email: Annotated[str, AfterValidator(normalize_email)] | None = None
    phone: Phone | None = None
    brand_name: BrandName
    vertical: Annotated[str, Field(max_length=64)] | None = None
    pin: bool = False

    @model_validator(mode="after")
    def _one_recipient(self) -> Self:
        if (self.email is None) == (self.phone is None):
            raise ValueError("send email or phone")
        return self


class PhotoRequestCreatedOut(BaseModel):
    """The only response that carries the link."""

    id: uuid.UUID
    url: str
    pin: str | None
    expires_at: datetime


class Shot(BaseModel):
    text: str
    icon: str


class PhotoRequestView(BaseModel):
    """What the owner's page shows: never the PIN, the recipient or ids."""

    brand_name: str
    shots: list[Shot]
    sender_name: str
    sender_email: str
    expires_at: datetime
    pin_required: bool
    files_received: int
    max_files: int


class PinIn(BaseModel):
    pin: Pin


class ReceivedFileOut(BaseModel):
    id: uuid.UUID
    name: str


@brand_router.post("/{brand_id}/photo-requests", status_code=201)
async def create_photo_request(
    brand_id: uuid.UUID,
    body: PhotoRequestIn,
    db: Db,
    member: BrandAccess,
    mailer: Mailer,
    messenger: Messenger,
) -> PhotoRequestCreatedOut:
    request, url = await photo_requests.create(
        db,
        mailer,
        messenger,
        member.workspace_id,
        brand_id,
        member.user_id,
        email=body.email,
        phone=body.phone,
        brand_name=body.brand_name,
        vertical=body.vertical,
        pin=body.pin,
    )
    return PhotoRequestCreatedOut(
        id=request.id, url=url, pin=request.pin, expires_at=request.expires_at
    )


@brand_router.post("/{brand_id}/photo-requests/skip", status_code=204, response_class=Response)
async def skip_photo_request(brand_id: uuid.UUID, db: Db, member: BrandAccess) -> None:
    await photo_requests.skip(db, member.workspace_id, brand_id)


@router.get("/{token}")
async def read_photo_request(token: str, db: Db) -> PhotoRequestView:
    request = await photo_requests.read(db, token)
    return PhotoRequestView(
        brand_name=request.brand_name,
        shots=[Shot(**s) for s in photo_requests.shots_for(request.vertical)],
        sender_name=request.sender_name,
        sender_email=request.sender_email,
        expires_at=request.expires_at,
        pin_required=request.pin is not None,
        files_received=request.files_received,
        max_files=MAX_FILES,
    )


@router.post("/{token}/pin", status_code=204, response_class=Response)
async def check_photo_request_pin(token: str, body: PinIn, db: Db) -> None:
    await photo_requests.check_pin(db, token, body.pin)


@router.post("/{token}/files", status_code=201)
async def send_photo(
    token: str,
    db: Db,
    storage: Store,
    file: Annotated[UploadFile, File()],
    pin: Annotated[Pin | None, Form()] = None,
) -> ReceivedFileOut:
    data = await file.read(asset_media.MAX_IMAGE_BYTES + 1)
    view = await photo_requests.receive_file(db, storage, token, data, file.filename or "", pin)
    return ReceivedFileOut(id=view.asset.id, name=view.asset.name)
