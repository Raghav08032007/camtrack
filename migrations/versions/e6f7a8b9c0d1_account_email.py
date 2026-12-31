"""Confirming an email address and resetting a password.

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0
Create Date: 2026-12-30

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e6f7a8b9c0d1'
down_revision = 'd5e6f7a8b9c0'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('session_version', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('users', sa.Column('email_confirmed_at', sa.DateTime(), nullable=True))
    # Accounts from before this check existed keep working without it
    op.execute("UPDATE users SET email_confirmed_at = created_at")
    op.create_table(
        'account_codes',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('purpose', sa.String(length=12), nullable=False),
        sa.Column('email', sa.String(length=180), nullable=False),
        sa.Column('code_hash', sa.String(length=64), nullable=False),
        sa.Column('tries', sa.Integer(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('used_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_account_codes_organization_id', 'account_codes', ['organization_id'])
    op.create_index('ix_account_codes_user_id', 'account_codes', ['user_id'])
    op.create_index('ix_account_codes_code_hash', 'account_codes', ['code_hash'])


def downgrade():
    op.drop_table('account_codes')
    op.drop_column('users', 'email_confirmed_at')
    op.drop_column('users', 'session_version')
