"""posts

Revision ID: 5d0e8b3f6a21
Revises: accd6d1a460e
Create Date: 2026-11-09 20:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '5d0e8b3f6a21'
down_revision: Union[str, Sequence[str], None] = 'accd6d1a460e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('posts',
    sa.Column('brand_id', sa.Uuid(), nullable=False),
    sa.Column('slot_id', sa.Uuid(), nullable=False),
    sa.Column('job_id', sa.Uuid(), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('workspace_id', sa.Uuid(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('draft', 'generating', 'needs_review', 'approved', 'rejected', 'scheduled', 'publishing', 'published', 'failed')", name=op.f('ck_posts_status_valid')),
    sa.ForeignKeyConstraint(['brand_id'], ['brands.id'], name=op.f('fk_posts_brand_id_brands'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], name=op.f('fk_posts_job_id_jobs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['slot_id'], ['calendar_slots.id'], name=op.f('fk_posts_slot_id_calendar_slots'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_posts_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_posts')),
    sa.UniqueConstraint('slot_id', name=op.f('uq_posts_slot_id'))
    )
    op.create_index('ix_posts_brand_id_id', 'posts', ['brand_id', 'id'], unique=False)
    op.create_index(op.f('ix_posts_job_id'), 'posts', ['job_id'], unique=False)
    op.create_index(op.f('ix_posts_workspace_id'), 'posts', ['workspace_id'], unique=False)
    op.create_table('post_variants',
    sa.Column('post_id', sa.Uuid(), nullable=False),
    sa.Column('platform', sa.String(length=16), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('hashtags', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('alt_text', sa.Text(), nullable=False),
    sa.Column('first_comment', sa.Text(), nullable=True),
    sa.Column('link', sa.String(length=2048), nullable=True),
    sa.Column('language', sa.String(length=35), nullable=False),
    sa.Column('visual_source', sa.String(length=16), nullable=False),
    sa.Column('asset_id', sa.Uuid(), nullable=True),
    sa.Column('ai_generated', sa.Boolean(), nullable=False),
    sa.Column('visual_reason', sa.Text(), nullable=False),
    sa.Column('review_flags', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('workspace_id', sa.Uuid(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("visual_source IN ('owner', 'uploaded', 'crawled', 'generated', 'none')", name=op.f('ck_post_variants_visual_source_valid')),
    sa.ForeignKeyConstraint(['asset_id'], ['assets.id'], name=op.f('fk_post_variants_asset_id_assets'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['post_id'], ['posts.id'], name=op.f('fk_post_variants_post_id_posts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_post_variants_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_post_variants')),
    sa.UniqueConstraint('post_id', 'platform', name=op.f('uq_post_variants_post_id'))
    )
    op.create_index(op.f('ix_post_variants_asset_id'), 'post_variants', ['asset_id'], unique=False)
    op.create_index(op.f('ix_post_variants_workspace_id'), 'post_variants', ['workspace_id'], unique=False)
    op.add_column('workspaces', sa.Column('ai_images', sa.String(length=16), server_default=sa.text("'fallback_only'"), nullable=False))
    op.create_check_constraint(op.f('ck_workspaces_ai_images_valid'), 'workspaces', "ai_images IN ('allowed', 'fallback_only', 'never')")


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations (NFR-R8)")
