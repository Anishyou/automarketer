import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, get_args

from email_validator import validate_email
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    exists,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import InstrumentedAttribute, Mapped, mapped_column, relationship
from sqlalchemy.sql.elements import ColumnElement

from app.db.base import Base, WorkspaceScoped


def normalize_email(raw: str) -> str:
    """The one stored and looked-up email form: ASCII, so Python and Postgres lowercasing agree."""
    ascii_email = validate_email(
        raw.strip(), check_deliverability=False, allow_smtputf8=False
    ).ascii_email
    if ascii_email is None:  # unreachable with allow_smtputf8=False; narrows the type
        raise ValueError("email is not ASCII")
    return ascii_email.lower()


class Role(StrEnum):
    owner = "owner"
    admin = "admin"
    editor = "editor"
    viewer = "viewer"


# FR-N2: whether posts may use AI images; real photos always come first.
AiImages = Literal["allowed", "fallback_only", "never"]


class Workspace(Base):
    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint(
            "ai_images IN (" + ", ".join(f"'{v}'" for v in get_args(AiImages)) + ")",
            name="ai_images_valid",
        ),
        CheckConstraint("num_nulls(text_provider, text_model) IN (0, 2)", name="text_route_whole"),
        CheckConstraint(
            "num_nulls(image_provider, image_model) IN (0, 2)", name="image_route_whole"
        ),
    )

    name: Mapped[str] = mapped_column(Text)
    ai_images: Mapped[str] = mapped_column(String(16), server_default=text("'fallback_only'"))
    # FR-E1: whether the scheduler tick writes posts for upcoming slots; Write posts ignores it.
    auto_write: Mapped[bool] = mapped_column(Boolean, server_default=true())
    # FR-L3: provider spend per UTC month; NULL, or more than the instance allows, means its cap.
    monthly_budget_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    # FR-L4: the IANA zone new brands start in; NULL: UTC, until the browser that adds one says.
    timezone: Mapped[str | None] = mapped_column(String(64))
    # FR-L4: words no post may use; the gate blocks a post that does (FR-E5).
    banned_words: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    # FR-E7: its own route for text and for images, each with its model; NULL: the instance's.
    text_provider: Mapped[str | None] = mapped_column(String(32))
    text_model: Mapped[str | None] = mapped_column(String(64))
    image_provider: Mapped[str | None] = mapped_column(String(32))
    image_model: Mapped[str | None] = mapped_column(String(64))
    # FR-L5: set while its deletion is planned: nothing runs, only the owner gets in, to read,
    # export or cancel; after this time it is deleted for good.
    delete_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


def not_deleting(workspace_id: InstrumentedAttribute[uuid.UUID]) -> ColumnElement[bool]:
    """Whether the row's workspace is in use, for the queries that start work on its own."""
    return ~exists().where(Workspace.id == workspace_id, Workspace.delete_after.is_not(None))


class User(Base):
    """Global: a user joins workspaces through Membership, so there is no workspace_id."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)

    email: Mapped[str] = mapped_column(String(320), unique=True)
    # NULL: no password set, so the user cannot log in.
    password_hash: Mapped[str | None] = mapped_column(Text)


class Membership(WorkspaceScoped, Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id"),
        CheckConstraint(
            "role IN (" + ", ".join(f"'{r.value}'" for r in Role) + ")", name="role_valid"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # varchar + CHECK, not a native enum: native enums are awkward in forward-only migrations.
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False, length=16))
    # FR-L4: whether they get the approval emails; only for a role that may approve.
    approval_emails: Mapped[bool] = mapped_column(Boolean, server_default=true())
    # FR-G7: their confirmed WhatsApp number (E.164) gets the approvals too. `whatsapp_check` is a
    # number that waits for its code: {phone, code_hash, expires_at, tries}.
    whatsapp: Mapped[str | None] = mapped_column(String(16))
    whatsapp_check: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))


class UserSession(Base):
    """Server-side session. Only the SHA-256 of the cookie token is stored."""

    __tablename__ = "sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(lazy="joined")


class ApiKey(WorkspaceScoped, Base):
    """An integrator's key (FR-A4). Only the SHA-256 of the key and its readable start are stored.
    It acts for `created_by`, within `role`, while that user is a member."""

    __tablename__ = "api_keys"
    __table_args__ = (
        CheckConstraint(
            "role IN (" + ", ".join(f"'{r.value}'" for r in Role) + ")", name="role_valid"
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    prefix: Mapped[str] = mapped_column(String(16))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False, length=16))
    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Invite(WorkspaceScoped, Base):
    """An open invite to join (FR-A5): the row goes when it is accepted, declined, cancelled or
    replaced. Only the SHA-256 of the emailed token is stored."""

    __tablename__ = "invites"
    __table_args__ = (
        UniqueConstraint("workspace_id", "email"),
        CheckConstraint(
            "role IN (" + ", ".join(f"'{r.value}'" for r in Role) + ")", name="role_valid"
        ),
    )

    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False, length=16))
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RateLimit(Base):
    """Fixed-window counter per key (app.services.rate_limit)."""

    __tablename__ = "rate_limits"

    key: Mapped[str] = mapped_column(String(400), unique=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    count: Mapped[int]
