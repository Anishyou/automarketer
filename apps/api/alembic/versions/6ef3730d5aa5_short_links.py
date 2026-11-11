"""short_links

Revision ID: 6ef3730d5aa5
Revises: cf10ee0d0ccd
Create Date: 2026-11-11 22:40:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "6ef3730d5aa5"
down_revision: Union[str, Sequence[str], None] = "cf10ee0d0ccd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            name,
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        )
        for name in ("created_at", "updated_at")
    ]


def _fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column],
        [f"{target}.id"],
        name=op.f(f"fk_{table}_{column}_{target}"),
        ondelete="CASCADE",
    )


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "short_links",
        sa.Column("brand_id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("post_variant_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("code", sa.String(length=11), nullable=False),
        sa.Column("url_hash", sa.String(length=64), nullable=False),
        sa.Column("short_url", sa.Text(), nullable=False),
        sa.Column("target_url", sa.Text(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        *_timestamps(),
        _fk("short_links", "brand_id", "brands"),
        _fk("short_links", "post_id", "posts"),
        _fk("short_links", "post_variant_id", "post_variants"),
        _fk("short_links", "workspace_id", "workspaces"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_short_links")),
        sa.UniqueConstraint("code", name=op.f("uq_short_links_code")),
        sa.UniqueConstraint(
            "post_variant_id", "url_hash", name=op.f("uq_short_links_post_variant_id")
        ),
    )
    for column in ("brand_id", "post_id", "workspace_id"):
        op.create_index(op.f(f"ix_short_links_{column}"), "short_links", [column], unique=False)
    op.create_table(
        "link_clicks",
        sa.Column("short_link_id", sa.Uuid(), nullable=False),
        sa.Column("brand_id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("post_variant_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("ua_class", sa.String(length=16), nullable=False),
        sa.Column("referrer_host", sa.String(length=253), nullable=True),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "ua_class IN ('in_app', 'mobile', 'desktop', 'other')",
            name=op.f("ck_link_clicks_ua_class_valid"),
        ),
        _fk("link_clicks", "short_link_id", "short_links"),
        _fk("link_clicks", "brand_id", "brands"),
        _fk("link_clicks", "post_id", "posts"),
        _fk("link_clicks", "post_variant_id", "post_variants"),
        _fk("link_clicks", "workspace_id", "workspaces"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_link_clicks")),
    )
    for column in ("short_link_id", "post_id", "workspace_id"):
        op.create_index(op.f(f"ix_link_clicks_{column}"), "link_clicks", [column], unique=False)
    op.create_index(
        "ix_link_clicks_brand_id_created_at", "link_clicks", ["brand_id", "created_at"]
    )
    op.create_index(
        "ix_link_clicks_post_variant_id_created_at",
        "link_clicks",
        ["post_variant_id", "created_at"],
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
