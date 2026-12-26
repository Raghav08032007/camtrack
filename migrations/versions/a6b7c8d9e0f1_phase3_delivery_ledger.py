"""Phase 3: edge delivery ledger (lost-event accounting), agent clock offset, event search index, recording switch.

Revision ID: a6b7c8d9e0f1
Revises: f5a6b7c8d9e0
Create Date: 2026-12-24

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a6b7c8d9e0f1'
down_revision = 'f5a6b7c8d9e0'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('cameras') as batch_op:
        batch_op.add_column(sa.Column('recording_enabled', sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table('edge_agents') as batch_op:
        batch_op.add_column(sa.Column('delivery_json', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('clock_skew_s', sa.Float(), nullable=True))
    with op.batch_alter_table('events') as batch_op:
        batch_op.add_column(sa.Column('agent_ledger', sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column('agent_seq', sa.Integer(), nullable=True))
        batch_op.create_index('ix_events_ledger_seq', ['agent_ledger', 'agent_seq'], unique=False)
        batch_op.create_index('ix_events_org_time', ['organization_id', 'occurred_at'], unique=False)


def downgrade():
    with op.batch_alter_table('events') as batch_op:
        batch_op.drop_index('ix_events_org_time')
        batch_op.drop_index('ix_events_ledger_seq')
        batch_op.drop_column('agent_seq')
        batch_op.drop_column('agent_ledger')
    with op.batch_alter_table('edge_agents') as batch_op:
        batch_op.drop_column('clock_skew_s')
        batch_op.drop_column('delivery_json')
    with op.batch_alter_table('cameras') as batch_op:
        batch_op.drop_column('recording_enabled')
