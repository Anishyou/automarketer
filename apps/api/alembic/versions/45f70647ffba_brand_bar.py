"""brand_bar

Revision ID: 45f70647ffba
Revises: 92294d1c1d37
Create Date: 2026-12-07 10:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "45f70647ffba"
down_revision: Union[str, Sequence[str], None] = "92294d1c1d37"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # The server default fills existing brands: their image posts get no brand-colour band.
    op.add_column(
        "brands",
        sa.Column("brand_bar", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
