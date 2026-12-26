"""Phase 7: rule change history (for undo) and the shop's opening hours.

Revision ID: c8d9e0f1a2b3
Revises: b7c8d9e0f1a2
Create Date: 2026-12-25

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c8d9e0f1a2b3'
down_revision = 'b7c8d9e0f1a2'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('organizations') as batch_op:
        batch_op.add_column(sa.Column('opening_hours', sa.JSON(), nullable=True))

    op.create_table(
        'rule_changes',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('rule_id', sa.Integer(), nullable=True),
        sa.Column('rule_name', sa.String(length=120), nullable=False),
        sa.Column('action', sa.String(length=16), nullable=False),
        sa.Column('source', sa.String(length=16), nullable=False),
        sa.Column('before_json', sa.JSON(), nullable=True),
        sa.Column('after_json', sa.JSON(), nullable=True),
        sa.Column('request_text', sa.String(length=500), nullable=True),
        sa.Column('undone_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_rule_changes_organization_id', 'rule_changes', ['organization_id'])
    op.create_index('ix_rule_changes_created_at', 'rule_changes', ['created_at'])


def downgrade():
    op.drop_index('ix_rule_changes_created_at', table_name='rule_changes')
    op.drop_index('ix_rule_changes_organization_id', table_name='rule_changes')
    op.drop_table('rule_changes')
    with op.batch_alter_table('organizations') as batch_op:
        batch_op.drop_column('opening_hours')
