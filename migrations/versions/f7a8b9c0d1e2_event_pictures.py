"""Search in alert photos: what each photo shows, as numbers, and the text that could be read in it.

Revision ID: f7a8b9c0d1e2
Revises: e6f7a8b9c0d1
Create Date: 2026-12-31

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f7a8b9c0d1e2'
down_revision = 'e6f7a8b9c0d1'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('organizations', sa.Column('picture_search_enabled', sa.Boolean(), nullable=False,
                                             server_default=sa.false()))
    op.create_table(
        'event_pictures',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('event_id', sa.Integer(), sa.ForeignKey('events.id', ondelete='CASCADE'), nullable=False),
        sa.Column('model', sa.String(length=48), nullable=False),
        sa.Column('vectors', sa.LargeBinary(length=65535), nullable=True),
        sa.Column('text_read', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('event_id', name='uq_event_pictures_event'),
    )
    op.create_index('ix_event_pictures_organization_id', 'event_pictures', ['organization_id'])


def downgrade():
    op.drop_table('event_pictures')
    op.drop_column('organizations', 'picture_search_enabled')
