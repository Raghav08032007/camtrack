"""Phase 1: camera identity/health columns, agent offline alert marker, edge command queue

Revision ID: e4f5a6b7c8d9
Revises: d3f4a5b6c7e8
"""
from alembic import op
import sqlalchemy as sa

revision = 'e4f5a6b7c8d9'
down_revision = 'd3f4a5b6c7e8'
branch_labels = None
depends_on = None

CAMERA_COLUMNS = [
    sa.Column('source_kind', sa.String(length=16), nullable=False, server_default='rtsp'),
    sa.Column('brand', sa.String(length=40), nullable=True),
    sa.Column('mac_address', sa.String(length=17), nullable=True),
    sa.Column('onvif_id', sa.String(length=128), nullable=True),
    sa.Column('stream_path', sa.String(length=255), nullable=True),
    sa.Column('health_state', sa.String(length=16), nullable=True),
    sa.Column('health_detail', sa.String(length=255), nullable=True),
    sa.Column('health_checked_at', sa.DateTime(), nullable=True),
]


def upgrade():
    with op.batch_alter_table('cameras') as batch:
        for col in CAMERA_COLUMNS:
            batch.add_column(col.copy())
    with op.batch_alter_table('edge_agents') as batch:
        batch.add_column(sa.Column('offline_alerted_at', sa.DateTime(), nullable=True))
        batch.add_column(sa.Column('agent_version', sa.String(length=32), nullable=True))

    op.create_table(
        'edge_commands',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('organization_id', sa.Integer(), nullable=False),
        sa.Column('edge_agent_id', sa.Integer(), nullable=False),
        sa.Column('created_by_user_id', sa.Integer(), nullable=True),
        sa.Column('kind', sa.String(length=24), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('payload_encrypted', sa.Text(), nullable=True),
        sa.Column('result_json', sa.JSON(), nullable=True),
        sa.Column('result_secret_encrypted', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('picked_at', sa.DateTime(), nullable=True),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['edge_agent_id'], ['edge_agents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_edge_commands_organization_id', 'edge_commands', ['organization_id'])
    op.create_index('ix_edge_commands_edge_agent_id', 'edge_commands', ['edge_agent_id'])


def downgrade():
    op.drop_table('edge_commands')
    with op.batch_alter_table('edge_agents') as batch:
        batch.drop_column('agent_version')
        batch.drop_column('offline_alerted_at')
    with op.batch_alter_table('cameras') as batch:
        for col in reversed(CAMERA_COLUMNS):
            batch.drop_column(col.name)
