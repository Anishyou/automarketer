"""brand drafts held until

Revision ID: c3a9e5d17f48
Revises: 45f70647ffba
Create Date: 2026-12-24 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c3a9e5d17f48"
down_revision: Union[str, Sequence[str], None] = "45f70647ffba"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "brands", sa.Column("drafts_held_until", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
