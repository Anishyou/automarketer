"""job reference indexes

Revision ID: b7e2d4f19a03
Revises: 529cf232e5fe
Create Date: 2026-11-12 18:00:00.000000

"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7e2d4f19a03"
down_revision: Union[str, Sequence[str], None] = "529cf232e5fe"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # The retention purge deletes jobs; each ON DELETE SET NULL then looks these columns up.
    op.create_index(op.f("ix_posts_pending_job_id"), "posts", ["pending_job_id"], unique=False)
    op.create_index(
        op.f("ix_strategies_pillars_job_id"), "strategies", ["pillars_job_id"], unique=False
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
