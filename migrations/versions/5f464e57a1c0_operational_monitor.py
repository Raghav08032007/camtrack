"""Operational watch rules and idempotent edge events."""
from alembic import op
import sqlalchemy as sa

revision = '5f464e57a1c0'
down_revision = 'dcb8ede1916a'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('operational_rules',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('camera_id', sa.Integer(), sa.ForeignKey('cameras.id', ondelete='CASCADE'), nullable=False),
        sa.Column('requirement', sa.String(300), nullable=False),
        sa.Column('metric', sa.String(48), nullable=False),
        sa.Column('threshold', sa.Float(), nullable=False),
        sa.Column('cooldown_seconds', sa.Integer(), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('last_alert_at', sa.DateTime(), nullable=True))
    op.create_index('ix_operational_rules_organization_id', 'operational_rules', ['organization_id'])
    op.create_index('ix_operational_rules_camera_id', 'operational_rules', ['camera_id'])
    op.add_column('events', sa.Column('source_uid', sa.String(36), nullable=True))
    op.create_index('ix_events_source_uid', 'events', ['source_uid'], unique=True)


def downgrade():
    op.drop_index('ix_events_source_uid', table_name='events')
    op.drop_column('events', 'source_uid')
    op.drop_table('operational_rules')
