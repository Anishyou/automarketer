"""review_events

Revision ID: 9a636d55d6dc
Revises: 5d0e8b3f6a21
Create Date: 2026-11-11 10:17:37.498907

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '9a636d55d6dc'
down_revision: Union[str, Sequence[str], None] = '5d0e8b3f6a21'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('review_events',
    sa.Column('post_id', sa.Uuid(), nullable=False),
    sa.Column('actor_id', sa.Uuid(), nullable=True),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('reasons', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('diff', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('workspace_id', sa.Uuid(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('approve', 'reject', 'edit', 'undo', 'regenerated')", name=op.f('ck_review_events_kind_valid')),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], name=op.f('fk_review_events_actor_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['post_id'], ['posts.id'], name=op.f('fk_review_events_post_id_posts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_review_events_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_review_events'))
    )
    op.create_index('ix_review_events_post_id_id', 'review_events', ['post_id', 'id'], unique=False)
    op.create_index(op.f('ix_review_events_workspace_id'), 'review_events', ['workspace_id'], unique=False)
    op.add_column('posts', sa.Column('version', sa.Integer(), server_default=sa.text('1'), nullable=False))
    op.add_column('posts', sa.Column('pending_job_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_posts_pending_job_id_jobs'), 'posts', 'jobs', ['pending_job_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
