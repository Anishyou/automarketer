"""Members and invites (FR-A3, FR-A5). Any member sees who is in the workspace; owners and admins
invite, change roles and remove. People only: an API key can't manage who has access.
The invited person reads, accepts or declines at the public /v1/invite-links/{token}."""

import uuid
from datetime import datetime
from typing import Annotated, Self

from fastapi import APIRouter, Depends, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool, model_validator

from app.api.auth import MeOut, me_out, set_session_cookie
from app.api.deps import Db, auth_ip_limit, authorize
from app.api.photo_requests import Mailer
from app.core.permissions import Assignable, Permission
from app.domain.accounts import Invite, Membership, Role, normalize_email
from app.services import invites, members

workspace_access = authorize(read=Permission.view, write=Permission.manage, allow_keys=False)
member_access = authorize(
    read=Permission.view, write=Permission.manage, resource=Membership, allow_keys=False
)
invite_access = authorize(
    read=Permission.view, write=Permission.manage, resource=Invite, allow_keys=False
)

workspace_router = APIRouter(
    prefix="/v1/workspaces/{workspace_id}", dependencies=[Depends(workspace_access)]
)
member_router = APIRouter(prefix="/v1/memberships", dependencies=[Depends(member_access)])
invite_router = APIRouter(prefix="/v1/invites", dependencies=[Depends(invite_access)])
link_router = APIRouter(prefix="/v1/invite-links")


class RoleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Assignable


class MemberIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Assignable | None = None
    approval_emails: StrictBool | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if self.role is None and self.approval_emails is None:
            raise ValueError("send role or approval_emails")
        return self


class InviteIn(RoleIn):
    email: Annotated[str, AfterValidator(normalize_email)]


class MemberOut(BaseModel):
    id: uuid.UUID  # the membership's
    user_id: uuid.UUID
    email: str
    role: Role
    # Whether they get the approval emails; a role that may not approve never does.
    approval_emails: bool
    joined_at: datetime


class InviteOut(BaseModel):
    """Never the link: only the email holds it."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    role: Role
    expires_at: datetime


class MembersOut(BaseModel):
    items: list[MemberOut]
    invites: list[InviteOut]


class InviteView(BaseModel):
    """What the invited person sees."""

    workspace_name: str
    inviter: str | None  # an email
    email: str
    role: Role
    expires_at: datetime
    has_account: bool  # sign in with its password, else choose one


class AcceptIn(BaseModel):
    password: str = Field(min_length=10, max_length=256)


def _member(member: Membership, email: str) -> MemberOut:
    return MemberOut(
        id=member.id,
        user_id=member.user_id,
        email=email,
        role=member.role,
        approval_emails=member.approval_emails,
        joined_at=member.created_at,
    )


@workspace_router.get("/members")
async def list_members(workspace_id: uuid.UUID, db: Db) -> MembersOut:
    found, waiting = await members.list_all(db, workspace_id)
    return MembersOut(
        items=[_member(member, email) for member, email in found],
        invites=[InviteOut.model_validate(invite) for invite in waiting],
    )


@workspace_router.post("/invites", status_code=201)
async def invite_member(
    workspace_id: uuid.UUID,
    body: InviteIn,
    db: Db,
    me: Annotated[Membership, Depends(workspace_access)],
    mailer: Mailer,
) -> InviteOut:
    invite = await invites.create(db, mailer, workspace_id, me.user_id, body.email, body.role)
    return InviteOut.model_validate(invite)


@member_router.patch("/{membership_id}")
async def update_member(
    membership_id: uuid.UUID,
    body: MemberIn,
    db: Db,
    me: Annotated[Membership, Depends(member_access)],
) -> MemberOut:
    changed = await members.update(db, membership_id, me.user_id, body.role, body.approval_emails)
    return _member(*changed)


@member_router.delete("/{membership_id}", status_code=204)
async def remove_member(
    membership_id: uuid.UUID, db: Db, me: Annotated[Membership, Depends(member_access)]
) -> None:
    await members.remove(db, membership_id, me.user_id)


@invite_router.patch("/{invite_id}")
async def change_invite_role(
    invite_id: uuid.UUID,
    body: RoleIn,
    db: Db,
    me: Annotated[Membership, Depends(invite_access)],
) -> InviteOut:
    return InviteOut.model_validate(await invites.change_role(db, invite_id, me.user_id, body.role))


@invite_router.delete("/{invite_id}", status_code=204)
async def cancel_invite(
    invite_id: uuid.UUID, db: Db, me: Annotated[Membership, Depends(invite_access)]
) -> None:
    await invites.cancel(db, invite_id, me.user_id)


@link_router.get("/{token}")
async def read_invite(token: str, db: Db) -> InviteView:
    invite, workspace_name, inviter, has_account = await invites.read(db, token)
    return InviteView(
        workspace_name=workspace_name,
        inviter=inviter,
        email=invite.email,
        role=invite.role,
        expires_at=invite.expires_at,
        has_account=has_account,
    )


@link_router.post("/{token}/accept", dependencies=[Depends(auth_ip_limit)])
async def accept_invite(token: str, body: AcceptIn, db: Db, response: Response) -> MeOut:
    user, session = await invites.accept(db, token, body.password)
    set_session_cookie(response, session)
    return await me_out(db, user)


@link_router.post("/{token}/decline", status_code=204)
async def decline_invite(token: str, db: Db) -> None:
    await invites.decline(db, token)
