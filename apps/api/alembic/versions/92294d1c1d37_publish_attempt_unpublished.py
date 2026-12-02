"""publish_attempt_unpublished

Revision ID: 92294d1c1d37
Revises: 3399e9005043
Create Date: 2026-12-02 10:30:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "92294d1c1d37"
down_revision: Union[str, Sequence[str], None] = "3399e9005043"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "publish_attempts",
        sa.Column("unpublished_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
