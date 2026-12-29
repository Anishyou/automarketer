"""linkedin social accounts

Revision ID: 468c19e7dab9
Revises: 963f77ee2343
Create Date: 2026-12-29 00:03:11.276172

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '468c19e7dab9'
down_revision: Union[str, Sequence[str], None] = '963f77ee2343'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('posts', sa.Column('export_ahead', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.drop_constraint(op.f('ck_social_accounts_platform_valid'), 'social_accounts', type_='check')
    op.create_check_constraint(op.f('ck_social_accounts_platform_valid'), 'social_accounts', "platform IN ('instagram', 'facebook', 'gbp', 'linkedin')")


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
