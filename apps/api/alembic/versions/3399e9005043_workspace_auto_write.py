"""workspace_auto_write

Revision ID: 3399e9005043
Revises: b7e2d4f19a03
Create Date: 2026-11-13 14:03:21.327101

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3399e9005043"
down_revision: Union[str, Sequence[str], None] = "b7e2d4f19a03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # The server default fills existing workspaces: automatic writing is on for them too.
    op.add_column(
        "workspaces",
        sa.Column("auto_write", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
