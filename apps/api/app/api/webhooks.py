"""GET and POST /v1/workspaces/{workspace_id}/webhooks, DELETE /v1/webhooks/{webhook_id} and POST
…/test (FR-G6). Signed-in owners and admins only: an address and its secret can be credentials."""

import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.api.deps import Db, authorize
from app.api.validation import CONTROL, refuse
from app.core.permissions import Permission
from app.core.safe_http import SafeHttpClient
from app.core.security import SecretBox
from app.domain.accounts import Membership
from app.domain.webhooks import Webhook, WebhookEvent
from app.services import webhooks

workspace_access = authorize(read=Permission.manage, write=Permission.manage, allow_keys=False)
access = authorize(
    read=Permission.manage, write=Permission.manage, resource=Webhook, allow_keys=False
)

workspace_router = APIRouter(
    prefix="/v1/workspaces/{workspace_id}/webhooks", dependencies=[Depends(workspace_access)]
)
router = APIRouter(prefix="/v1/webhooks/{webhook_id}", dependencies=[Depends(access)])


async def webhook_client() -> AsyncIterator[SafeHttpClient]:
    async with SafeHttpClient(timeout=webhooks.TIMEOUT) as client:
        yield client


def _box(request: Request) -> SecretBox:
    box: SecretBox = request.app.state.secret_box
    return box


def _https(value: str) -> str:
    try:
        url = urlsplit(value)
        valid = url.scheme == "https" and bool(url.hostname) and url.port != 0
    except ValueError:
        valid = False
    if not valid or "@" in url.netloc or " " in value:
        raise ValueError("must be a full https address without a user name or password")
    return value


class WebhookIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
        refuse(CONTROL),
        AfterValidator(_https),
    ]
    events: Annotated[
        list[WebhookEvent],
        Field(min_length=1, max_length=10),
        AfterValidator(lambda events: list(dict.fromkeys(events))),
    ]


class WebhookOut(BaseModel):
    """Never the secret. `last_status` is null when the last attempt had no answer; `off`: it failed
    so often that nothing is sent until a test gets through."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    url: str
    events: list[WebhookEvent]
    created_at: datetime
    last_delivery_at: datetime | None
    last_status: int | None
    off: bool


class WebhooksOut(BaseModel):
    items: list[WebhookOut]


class WebhookCreatedOut(WebhookOut):
    secret: str  # shown this once


class WebhookTestOut(BaseModel):
    delivered: bool  # the address answered with a 2xx
    status: int | None  # null: no answer


@workspace_router.get("")
async def list_webhooks(workspace_id: uuid.UUID, db: Db) -> WebhooksOut:
    hooks = await webhooks.list_for_workspace(db, workspace_id)
    return WebhooksOut(items=[WebhookOut.model_validate(hook) for hook in hooks])


@workspace_router.post("", status_code=201)
async def create_webhook(
    workspace_id: uuid.UUID,
    body: WebhookIn,
    db: Db,
    member: Annotated[Membership, Depends(workspace_access)],
    box: Annotated[SecretBox, Depends(_box)],
) -> WebhookCreatedOut:
    hook, secret = await webhooks.create(
        db, box, workspace_id, member.user_id, body.url, body.events
    )
    return WebhookCreatedOut(**WebhookOut.model_validate(hook).model_dump(), secret=secret)


@router.delete("", status_code=204)
async def remove_webhook(
    webhook_id: uuid.UUID, db: Db, member: Annotated[Membership, Depends(access)]
) -> None:
    await webhooks.remove(db, webhook_id, member.user_id)


@router.post("/test")
async def test_webhook(
    webhook_id: uuid.UUID,
    db: Db,
    client: Annotated[SafeHttpClient, Depends(webhook_client)],
    box: Annotated[SecretBox, Depends(_box)],
) -> WebhookTestOut:
    status = await webhooks.test(db, client, box, webhook_id)
    return WebhookTestOut(delivered=webhooks.delivered(status), status=status)
