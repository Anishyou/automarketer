"""asset_deleted_with_parent

Revision ID: c88d322dfc16
Revises: 45f70647ffba
Create Date: 2026-12-07 16:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c88d322dfc16"
down_revision: Union[str, Sequence[str], None] = "45f70647ffba"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "assets",
        sa.Column(
            "deleted_with_parent", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    # Deletes made before this revision keep the old rule (equal stamps), so they restore as before.
    op.execute(
        "UPDATE assets c SET deleted_with_parent = true FROM assets p "
        "WHERE c.parent_id = p.id AND c.deleted_at IS NOT NULL AND c.deleted_at = p.deleted_at"
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
