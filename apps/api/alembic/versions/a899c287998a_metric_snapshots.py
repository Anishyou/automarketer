"""metric_snapshots

Revision ID: a899c287998a
Revises: 529cf232e5fe
Create Date: 2026-11-12 13:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "a899c287998a"
down_revision: Union[str, Sequence[str], None] = "529cf232e5fe"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

HORIZONS = (
    "1h", "24h", "72h", "7d", "14d", "21d", "28d", "35d", "42d", "49d", "56d", "63d", "70d", "77d",
    "84d",
)  # fmt: skip


def _fk(column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column],
        [f"{target}.id"],
        name=op.f(f"fk_metric_snapshots_{column}_{target}"),
        ondelete="CASCADE",
    )


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "metric_snapshots",
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("post_variant_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("horizon", sa.String(length=8), nullable=False),
        *(
            sa.Column(name, sa.Integer(), nullable=True)
            for name in ("impressions", "reach", "likes", "comments", "shares", "saves", "clicks")
        ),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        *(
            sa.Column(
                name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
            )
            for name in ("created_at", "updated_at")
        ),
        sa.CheckConstraint(
            "horizon IN (" + ", ".join(f"'{h}'" for h in HORIZONS) + ")",
            name=op.f("ck_metric_snapshots_horizon_valid"),
        ),
        _fk("post_id", "posts"),
        _fk("post_variant_id", "post_variants"),
        _fk("workspace_id", "workspaces"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_metric_snapshots")),
        sa.UniqueConstraint(
            "post_variant_id", "horizon", name=op.f("uq_metric_snapshots_post_variant_id")
        ),
    )
    for column in ("post_id", "workspace_id"):
        op.create_index(
            op.f(f"ix_metric_snapshots_{column}"), "metric_snapshots", [column], unique=False
        )


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
