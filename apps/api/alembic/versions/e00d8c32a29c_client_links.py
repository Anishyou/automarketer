"""client links

Revision ID: e00d8c32a29c
Revises: 3263ab919c83
Create Date: 2026-12-29 00:33:30.515433

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e00d8c32a29c'
down_revision: Union[str, Sequence[str], None] = '3263ab919c83'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('client_links',
    sa.Column('brand_id', sa.Uuid(), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_opened_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('workspace_id', sa.Uuid(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['brand_id'], ['brands.id'], name=op.f('fk_client_links_brand_id_brands'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_client_links_created_by_users'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_client_links_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_client_links'))
    )
    op.create_index(op.f('ix_client_links_brand_id'), 'client_links', ['brand_id'], unique=False)
    op.create_index(op.f('ix_client_links_workspace_id'), 'client_links', ['workspace_id'], unique=False)
    op.create_table('post_comments',
    sa.Column('post_id', sa.Uuid(), nullable=False),
    sa.Column('client_link_id', sa.Uuid(), nullable=True),
    sa.Column('author', sa.String(length=80), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('post_version', sa.Integer(), nullable=False),
    sa.Column('workspace_id', sa.Uuid(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['client_link_id'], ['client_links.id'], name=op.f('fk_post_comments_client_link_id_client_links'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['post_id'], ['posts.id'], name=op.f('fk_post_comments_post_id_posts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_post_comments_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_post_comments'))
    )
    op.create_index('ix_post_comments_post_id_id', 'post_comments', ['post_id', 'id'], unique=False)
    op.create_index(op.f('ix_post_comments_workspace_id'), 'post_comments', ['workspace_id'], unique=False)
    op.add_column('review_events', sa.Column('client', sa.String(length=80), nullable=True))
    op.drop_constraint(op.f('ck_review_events_channel_valid'), 'review_events', type_='check')
    op.create_check_constraint(op.f('ck_review_events_channel_valid'), 'review_events', "channel IN ('app', 'email', 'auto', 'whatsapp', 'client')")


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
