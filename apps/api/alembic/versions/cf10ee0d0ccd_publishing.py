"""publishing

Revision ID: cf10ee0d0ccd
Revises: 5d0e8b3f6a21
Create Date: 2026-11-11 10:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "cf10ee0d0ccd"
down_revision: Union[str, Sequence[str], None] = "5d0e8b3f6a21"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "publish_attempts",
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("post_variant_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("remote_id", sa.String(length=200), nullable=True),
        sa.Column("url", sa.String(length=2048), nullable=True),
        sa.Column("export_key", sa.String(length=200), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint("attempt_no >= 1", name=op.f("ck_publish_attempts_attempt_no_positive")),
        sa.CheckConstraint(
            "status IN ('publishing', 'succeeded', 'failed', 'unknown')",
            name=op.f("ck_publish_attempts_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_publish_attempts_job_id_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["posts.id"],
            name=op.f("fk_publish_attempts_post_id_posts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["post_variant_id"],
            ["post_variants.id"],
            name=op.f("fk_publish_attempts_post_variant_id_post_variants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_publish_attempts_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_publish_attempts")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_publish_attempts_idempotency_key")),
        sa.UniqueConstraint(
            "post_variant_id", "attempt_no", name=op.f("uq_publish_attempts_post_variant_id")
        ),
    )
    op.create_index(
        op.f("ix_publish_attempts_job_id"), "publish_attempts", ["job_id"], unique=False
    )
    op.create_index(
        op.f("ix_publish_attempts_post_id"), "publish_attempts", ["post_id"], unique=False
    )
    op.create_index(
        op.f("ix_publish_attempts_workspace_id"), "publish_attempts", ["workspace_id"], unique=False
    )
    op.add_column("posts", sa.Column("publish_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("posts", sa.Column("publish_job_id", sa.Uuid(), nullable=True))
    op.add_column("posts", sa.Column("failure_reason", sa.Text(), nullable=True))
    op.add_column(
        "posts", sa.Column("publish_round", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "posts", sa.Column("publish_recoveries", sa.Integer(), server_default="0", nullable=False)
    )
    op.create_foreign_key(
        op.f("fk_posts_publish_job_id_jobs"),
        "posts",
        "jobs",
        ["publish_job_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_posts_publish_job_id"), "posts", ["publish_job_id"], unique=False)
    op.create_index("ix_posts_status_publish_at", "posts", ["status", "publish_at"], unique=False)
    # Autogenerate does not compare check constraints: the status list is changed by hand.
    op.drop_constraint(op.f("ck_posts_status_valid"), "posts", type_="check")
    op.create_check_constraint(
        op.f("ck_posts_status_valid"),
        "posts",
        "status IN ('draft', 'generating', 'needs_review', 'approved', 'rejected', 'scheduled', 'publishing', 'published', 'exported', 'failed')",
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
