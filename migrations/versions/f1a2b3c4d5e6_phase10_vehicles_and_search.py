"""Phase 10: plate reading switch (off by default), the owner's vehicle lists, and search result marks.

Revision ID: f1a2b3c4d5e6
Revises: e0f1a2b3c4d5
Create Date: 2026-12-26

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f1a2b3c4d5e6'
down_revision = 'e0f1a2b3c4d5'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('organizations') as batch_op:
        batch_op.add_column(sa.Column('plate_reading_enabled', sa.Boolean(), nullable=False,
                                      server_default=sa.false()))

    op.create_table(
        'vehicle_list_entries',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('plate', sa.String(length=16), nullable=False),
        sa.Column('list_type', sa.String(length=8), nullable=False),
        sa.Column('label', sa.String(length=80), nullable=True),
        sa.Column('note', sa.String(length=160), nullable=True),
        sa.Column('created_by_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('organization_id', 'plate', name='uq_vehicle_list_org_plate'),
    )
    op.create_index('ix_vehicle_list_entries_organization_id', 'vehicle_list_entries', ['organization_id'])

    op.create_table(
        'search_feedback',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('query_text', sa.String(length=200), nullable=False),
        sa.Column('event_id', sa.Integer(), sa.ForeignKey('events.id', ondelete='CASCADE'), nullable=False),
        sa.Column('relevant', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('organization_id', 'query_text', 'event_id', name='uq_search_feedback'),
    )
    op.create_index('ix_search_feedback_organization_id', 'search_feedback', ['organization_id'])


def downgrade():
    op.drop_index('ix_search_feedback_organization_id', table_name='search_feedback')
    op.drop_table('search_feedback')
    op.drop_index('ix_vehicle_list_entries_organization_id', table_name='vehicle_list_entries')
    op.drop_table('vehicle_list_entries')
    with op.batch_alter_table('organizations') as batch_op:
        batch_op.drop_column('plate_reading_enabled')
