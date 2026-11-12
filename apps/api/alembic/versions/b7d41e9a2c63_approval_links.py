"""approval_links

Revision ID: b7d41e9a2c63
Revises: cf10ee0d0ccd
Create Date: 2026-11-11 22:40:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b7d41e9a2c63"
down_revision: Union[str, Sequence[str], None] = "cf10ee0d0ccd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "approval_links",
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("post_version", sa.Integer(), nullable=False),
        sa.Column("shown", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("blocked", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_action", sa.String(length=8), nullable=True),
        sa.Column("used_version", sa.Integer(), nullable=True),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "used_action IN ('approve', 'skip')",
            name=op.f("ck_approval_links_used_action_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_approval_links_job_id_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["posts.id"],
            name=op.f("fk_approval_links_post_id_posts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_approval_links_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_approval_links_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approval_links")),
    )
    op.create_index(
        "ix_approval_links_job_id_user_id", "approval_links", ["job_id", "user_id"], unique=False
    )
    op.create_index(
        op.f("ix_approval_links_post_id"), "approval_links", ["post_id"], unique=False
    )
    op.create_index(
        op.f("ix_approval_links_workspace_id"), "approval_links", ["workspace_id"], unique=False
    )
    op.add_column(
        "brands",
        sa.Column("digest", sa.String(length=8), server_default=sa.text("'daily'"), nullable=False),
    )
    op.add_column("brands", sa.Column("quiet_start", sa.Time(), nullable=True))
    op.add_column("brands", sa.Column("quiet_end", sa.Time(), nullable=True))
    op.add_column("brands", sa.Column("digest_due_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f("ix_brands_digest_due_at"), "brands", ["digest_due_at"], unique=False)
    op.add_column(
        "review_events",
        sa.Column("channel", sa.String(length=8), server_default=sa.text("'app'"), nullable=False),
    )
    # Autogenerate does not compare check constraints: the new and changed ones are written by hand.
    op.create_check_constraint(
        op.f("ck_brands_digest_valid"), "brands", "digest IN ('daily', 'weekly', 'off')"
    )
    op.create_check_constraint(
        op.f("ck_brands_quiet_hours_valid"),
        "brands",
        "(quiet_start IS NULL AND quiet_end IS NULL)"
        " OR (quiet_start IS NOT NULL AND quiet_end IS NOT NULL AND quiet_start <> quiet_end)",
    )
    op.create_check_constraint(
        op.f("ck_review_events_channel_valid"), "review_events", "channel IN ('app', 'email')"
    )
    op.drop_constraint(op.f("ck_review_events_kind_valid"), "review_events", type_="check")
    op.create_check_constraint(
        op.f("ck_review_events_kind_valid"),
        "review_events",
        "kind IN ('approve', 'reject', 'edit', 'undo', 'regenerated', 'skip')",
    )
    op.drop_constraint(op.f("ck_posts_status_valid"), "posts", type_="check")
    op.create_check_constraint(
        op.f("ck_posts_status_valid"),
        "posts",
        "status IN ('draft', 'generating', 'needs_review', 'approved', 'rejected', 'scheduled', 'publishing', 'published', 'exported', 'failed', 'skipped')",
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
