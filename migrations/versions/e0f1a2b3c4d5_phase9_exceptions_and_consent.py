"""Phase 9: bill and gate checks (why an item needs a look, what the cameras showed), the gate register,
and a fuller staff consent record (method, recorded by, notice version, withdrawal).

Revision ID: e0f1a2b3c4d5
Revises: d9e0f1a2b3c4
Create Date: 2026-12-26

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e0f1a2b3c4d5'
down_revision = 'd9e0f1a2b3c4'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('pos_exceptions') as batch_op:
        batch_op.add_column(sa.Column('source', sa.String(length=16), nullable=False, server_default='pos'))
        batch_op.add_column(sa.Column('flag_rule', sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column('check_state', sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column('evidence_json', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('reviewed_by_user_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('import_batch', sa.String(length=32), nullable=True))
        batch_op.create_foreign_key('fk_pos_exceptions_reviewed_by', 'users', ['reviewed_by_user_id'], ['id'],
                                    ondelete='SET NULL')
        batch_op.create_index('ix_pos_exceptions_import_batch', ['import_batch'])

    op.create_table(
        'gate_register_entries',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('site_id', sa.Integer(), sa.ForeignKey('sites.id', ondelete='CASCADE'), nullable=False),
        sa.Column('occurred_at', sa.DateTime(), nullable=False),
        sa.Column('direction', sa.String(length=8), nullable=False),
        sa.Column('vehicle', sa.String(length=40), nullable=True),
        sa.Column('note', sa.String(length=120), nullable=True),
        sa.Column('import_batch', sa.String(length=32), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_gate_register_entries_organization_id', 'gate_register_entries', ['organization_id'])
    op.create_index('ix_gate_register_entries_site_id', 'gate_register_entries', ['site_id'])
    op.create_index('ix_gate_register_entries_occurred_at', 'gate_register_entries', ['occurred_at'])
    op.create_index('ix_gate_register_entries_import_batch', 'gate_register_entries', ['import_batch'])

    with op.batch_alter_table('staff_members') as batch_op:
        batch_op.add_column(sa.Column('consent_method', sa.String(length=24), nullable=True))
        batch_op.add_column(sa.Column('consent_recorded_by_user_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('consent_notice_version', sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column('consent_language', sa.String(length=8), nullable=True))
        batch_op.add_column(sa.Column('consent_withdrawn_at', sa.DateTime(), nullable=True))
        batch_op.create_foreign_key('fk_staff_members_consent_recorded_by', 'users', ['consent_recorded_by_user_id'],
                                    ['id'], ondelete='SET NULL')


def downgrade():
    with op.batch_alter_table('staff_members') as batch_op:
        batch_op.drop_constraint('fk_staff_members_consent_recorded_by', type_='foreignkey')
        for col in ('consent_withdrawn_at', 'consent_language', 'consent_notice_version',
                    'consent_recorded_by_user_id', 'consent_method'):
            batch_op.drop_column(col)

    op.drop_index('ix_gate_register_entries_import_batch', table_name='gate_register_entries')
    op.drop_index('ix_gate_register_entries_occurred_at', table_name='gate_register_entries')
    op.drop_index('ix_gate_register_entries_site_id', table_name='gate_register_entries')
    op.drop_index('ix_gate_register_entries_organization_id', table_name='gate_register_entries')
    op.drop_table('gate_register_entries')

    with op.batch_alter_table('pos_exceptions') as batch_op:
        batch_op.drop_index('ix_pos_exceptions_import_batch')
        batch_op.drop_constraint('fk_pos_exceptions_reviewed_by', type_='foreignkey')
        for col in ('import_batch', 'reviewed_by_user_id', 'evidence_json', 'check_state', 'flag_rule', 'source'):
            batch_op.drop_column(col)
