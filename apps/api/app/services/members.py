"""Workspace members (FR-A3, FR-A5): list, change a role, remove. The owner's row is fixed."""

import uuid

import structlog
from sqlalchemy import delete, func, select
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.permissions import Permission, allows
from app.domain.accounts import ApiKey, Invite, Membership, Role, User
from app.domain.client_links import ClientLink
from app.services import audit, whatsapp

log = structlog.get_logger()


async def list_all(
    db: AsyncSession, workspace_id: uuid.UUID
) -> tuple[list[tuple[Membership, str]], list[Invite]]:
    """The members with their emails, and the open invites (expired ones too), oldest first."""
    members = await db.execute(
        select(Membership, User.email)
        .join(User, User.id == Membership.user_id)
        .where(Membership.workspace_id == workspace_id)
        .order_by(Membership.created_at, Membership.id)
    )
    invites = await db.scalars(
        select(Invite).where(Invite.workspace_id == workspace_id).order_by(Invite.id)
    )
    return [(member, email) for member, email in members], list(invites)


async def _lock(
    db: AsyncSession, membership_id: uuid.UUID, *, owner_too: bool = False
) -> tuple[Membership, str]:
    """The member, locked so concurrent changes come one after the other, and their email."""
    row = (
        await db.execute(
            select(Membership, User.email)
            .join(User, User.id == Membership.user_id)
            .where(Membership.id == membership_id)
            .with_for_update(of=Membership)
            .execution_options(populate_existing=True)
        )
    ).one_or_none()
    if row is None:  # removed after authorize
        raise AppError("membership_not_found", 404, "Membership not found")
    member, email = row
    if not owner_too and allows(member.role, Permission.own):
        raise AppError("owner_fixed", 409, "The owner can't be changed or removed.")
    return member, email


async def update(
    db: AsyncSession,
    membership_id: uuid.UUID,
    actor_id: uuid.UUID,
    role: Role | None,
    approval_emails: bool | None,
) -> tuple[Membership, str]:
    """Sets what is not None; the owner's approval emails can change, their role can't."""
    member, email = await _lock(db, membership_id, owner_too=role is None)
    if approval_emails is not None:
        member.approval_emails = approval_emails
    if role is not None and member.role != role:
        audit.record(
            db,
            member.workspace_id,
            "member.role_changed",
            actor_id,
            member=email,
            role=role.value,
            previous=member.role.value,
        )
        member.role = role
        if not allows(role, Permission.edit):
            await whatsapp.forget(db, member, actor_id)
    await db.commit()
    return member, email


async def remove(db: AsyncSession, membership_id: uuid.UUID, actor_id: uuid.UUID) -> None:
    """They lose access at once, and so do their API keys here, also if they join again. The invites
    they sent and the client links they made stop working, so none of them is a way back in."""
    member, email = await _lock(db, membership_id)
    await db.execute(
        sql_update(ApiKey)
        .where(
            ApiKey.workspace_id == member.workspace_id,
            ApiKey.created_by == member.user_id,
            ApiKey.revoked_at.is_(None),
        )
        .values(revoked_at=func.now())
    )
    for invite in await db.scalars(
        delete(Invite)
        .where(Invite.workspace_id == member.workspace_id, Invite.invited_by == member.user_id)
        .returning(Invite)
    ):
        audit.record(db, member.workspace_id, "invite.cancelled", actor_id, member=invite.email)
    for link in await db.scalars(
        delete(ClientLink)
        .where(
            ClientLink.workspace_id == member.workspace_id, ClientLink.created_by == member.user_id
        )
        .returning(ClientLink)
    ):
        audit.record(
            db,
            member.workspace_id,
            "client_link.removed",
            actor_id,
            client_link_id=str(link.id),
            name=link.name,
        )
    audit.record(db, member.workspace_id, "member.removed", actor_id, member=email)
    await db.delete(member)
    await db.commit()
    log.info("member_removed", member_id=str(member.user_id), user_id=str(actor_id))
