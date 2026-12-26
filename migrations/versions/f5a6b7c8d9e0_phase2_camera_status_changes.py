"""Phase 2: camera status history (for measuring the hours each camera was online during a live run)

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
"""
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa

revision = 'f5a6b7c8d9e0'
down_revision = 'e4f5a6b7c8d9'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'camera_status_changes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('organization_id', sa.Integer(), nullable=False),
        sa.Column('camera_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('previous', sa.String(length=16), nullable=True),
        sa.Column('changed_at', sa.DateTime(), nullable=False),
        sa.Column('source', sa.String(length=24), nullable=True),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['camera_id'], ['cameras.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_camera_status_changes_organization_id', 'camera_status_changes', ['organization_id'])
    op.create_index('ix_camera_status_changes_camera_id', 'camera_status_changes', ['camera_id'])
    op.create_index('ix_camera_status_changes_changed_at', 'camera_status_changes', ['changed_at'])
    # Starting point: each existing camera's current status, as of now (its earlier history is unknown).
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    op.get_bind().execute(sa.text(
        "INSERT INTO camera_status_changes (organization_id, camera_id, status, previous, changed_at, source) "
        "SELECT organization_id, id, status, NULL, :now, 'migration' FROM cameras"), {"now": now})


def downgrade():
    op.drop_index('ix_camera_status_changes_changed_at', table_name='camera_status_changes')
    op.drop_index('ix_camera_status_changes_camera_id', table_name='camera_status_changes')
    op.drop_index('ix_camera_status_changes_organization_id', table_name='camera_status_changes')
    op.drop_table('camera_status_changes')
