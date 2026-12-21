"""Phase 0: drop retired owner-watch tables (they only held simulated efficiency scores)."""
from alembic import op
import sqlalchemy as sa

revision = 'a0c1e2d3f4b5'
down_revision = '83131d927ac1'
branch_labels = None
depends_on = None


def upgrade():
    # Dropping a table drops its indexes; MySQL refuses to drop FK-backing indexes on their own.
    op.drop_table('owner_watch_rules')
    op.drop_table('owner_activity_notes')


def downgrade():
    op.create_table('owner_activity_notes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('note_id', sa.String(length=48), nullable=False),
    sa.Column('watch_id', sa.String(length=48), nullable=True),
    sa.Column('organization_id', sa.Integer(), nullable=True),
    sa.Column('vertical', sa.String(length=32), nullable=False),
    sa.Column('camera_name', sa.String(length=120), nullable=False),
    sa.Column('zone_name', sa.String(length=120), nullable=False),
    sa.Column('owner_prompt', sa.Text(), nullable=False),
    sa.Column('frames_analyzed', sa.Integer(), nullable=False),
    sa.Column('unique_tracked_ids', sa.Integer(), nullable=False),
    sa.Column('people_count', sa.Integer(), nullable=False),
    sa.Column('things_count', sa.Integer(), nullable=False),
    sa.Column('labor_present', sa.Integer(), nullable=False),
    sa.Column('team_efficiency_score', sa.Float(), nullable=False),
    sa.Column('actions_json', sa.Text(), nullable=False),
    sa.Column('triggers_json', sa.Text(), nullable=False),
    sa.Column('severity', sa.String(length=16), nullable=False),
    sa.Column('reported_to_owner', sa.Boolean(), nullable=False),
    sa.Column('acknowledged', sa.Boolean(), nullable=False),
    sa.Column('acknowledged_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('owner_activity_notes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_owner_activity_notes_created_at'), ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_owner_activity_notes_note_id'), ['note_id'], unique=True)
        batch_op.create_index(batch_op.f('ix_owner_activity_notes_organization_id'), ['organization_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_owner_activity_notes_vertical'), ['vertical'], unique=False)
        batch_op.create_index(batch_op.f('ix_owner_activity_notes_watch_id'), ['watch_id'], unique=False)

    op.create_table('owner_watch_rules',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('watch_id', sa.String(length=48), nullable=False),
    sa.Column('organization_id', sa.Integer(), nullable=True),
    sa.Column('vertical', sa.String(length=32), nullable=False),
    sa.Column('owner_prompt', sa.Text(), nullable=False),
    sa.Column('camera_name', sa.String(length=120), nullable=False),
    sa.Column('zone_name', sa.String(length=120), nullable=False),
    sa.Column('language', sa.String(length=8), nullable=False),
    sa.Column('notify_channels_json', sa.Text(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('noted_count', sa.Integer(), nullable=False),
    sa.Column('last_evaluated_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('owner_watch_rules', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_owner_watch_rules_organization_id'), ['organization_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_owner_watch_rules_vertical'), ['vertical'], unique=False)
        batch_op.create_index(batch_op.f('ix_owner_watch_rules_watch_id'), ['watch_id'], unique=True)
