"""The signed-in member's own WhatsApp number for approvals (FR-G7), for people who may approve.
A number belongs to a person, so an API key can't set one."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.api.deps import Db, authorize
from app.core.permissions import Permission
from app.domain.accounts import Membership
from app.providers.messenger.base import Messenger as MessengerProvider
from app.providers.messenger.base import normalize_phone
from app.services import whatsapp

access = authorize(read=Permission.edit, write=Permission.edit, allow_keys=False)
router = APIRouter(prefix="/v1/workspaces/{workspace_id}/whatsapp", dependencies=[Depends(access)])


def get_messenger(request: Request) -> MessengerProvider | None:
    found: MessengerProvider | None = request.app.state.messenger
    return found


Messenger = Annotated[MessengerProvider | None, Depends(get_messenger)]
Phone = Annotated[str, Field(max_length=32), AfterValidator(normalize_phone)]
Me = Annotated[Membership, Depends(access)]


class PhoneIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone: Phone


class CodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]


class WhatsAppOut(BaseModel):
    available: bool  # whether this instance can send WhatsApp messages at all
    phone: str | None  # gets the approvals
    waiting_for: str | None  # a number that was sent a code and is not confirmed yet


def _out(member: Membership, messenger: MessengerProvider | None) -> WhatsAppOut:
    check = member.whatsapp_check
    return WhatsAppOut(
        available=messenger is not None,
        phone=member.whatsapp,
        waiting_for=check["phone"] if check else None,
    )


@router.get("")
async def read_whatsapp(
    workspace_id: uuid.UUID, db: Db, me: Me, messenger: Messenger
) -> WhatsAppOut:
    return _out(await whatsapp.read(db, workspace_id, me.user_id), messenger)


@router.put("")
async def set_whatsapp(
    workspace_id: uuid.UUID, body: PhoneIn, db: Db, me: Me, messenger: Messenger
) -> WhatsAppOut:
    """Sends a code to the number; `confirm` connects it."""
    member = await whatsapp.start(db, messenger, workspace_id, me.user_id, body.phone)
    return _out(member, messenger)


@router.post("/confirm")
async def confirm_whatsapp(
    workspace_id: uuid.UUID, body: CodeIn, db: Db, me: Me, messenger: Messenger
) -> WhatsAppOut:
    return _out(await whatsapp.confirm(db, workspace_id, me.user_id, body.code), messenger)


@router.delete("", status_code=204)
async def remove_whatsapp(workspace_id: uuid.UUID, db: Db, me: Me) -> None:
    await whatsapp.disconnect(db, workspace_id, me.user_id)
