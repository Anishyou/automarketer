"""whatsapp

Revision ID: 3263ab919c83
Revises: 468c19e7dab9
Create Date: 2026-12-29 00:16:57.680329

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '3263ab919c83'
down_revision: Union[str, Sequence[str], None] = '468c19e7dab9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('approval_links', sa.Column('channel', sa.String(length=8), server_default=sa.text("'email'"), nullable=False))
    op.add_column('memberships', sa.Column('whatsapp', sa.String(length=16), nullable=True))
    op.add_column('memberships', sa.Column('whatsapp_check', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True))
    op.add_column('photo_requests', sa.Column('phone', sa.String(length=16), nullable=True))
    op.alter_column('photo_requests', 'email',
               existing_type=sa.VARCHAR(length=320),
               nullable=True)
    op.create_check_constraint(op.f('ck_photo_requests_one_recipient'), 'photo_requests', 'num_nonnulls(email, phone) = 1')
    op.create_check_constraint(op.f('ck_approval_links_channel_valid'), 'approval_links', "channel IN ('email', 'whatsapp')")
    op.drop_constraint(op.f('ck_review_events_channel_valid'), 'review_events', type_='check')
    op.create_check_constraint(op.f('ck_review_events_channel_valid'), 'review_events', "channel IN ('app', 'email', 'auto', 'whatsapp')")


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
