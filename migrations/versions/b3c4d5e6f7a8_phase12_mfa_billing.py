"""Phase 12: encrypted MFA secrets with replay protection, Razorpay subscriptions and their webhook log.

Revision ID: b3c4d5e6f7a8
Revises: a2b3c4d5e6f7
Create Date: 2026-12-26

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b3c4d5e6f7a8'
down_revision = 'a2b3c4d5e6f7'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('users') as batch_op:
        # a Fernet token of a 32-character secret is ~140 characters; plain secrets are encrypted on next use
        batch_op.alter_column('mfa_secret', existing_type=sa.String(length=64), type_=sa.String(length=255),
                              existing_nullable=True)
        batch_op.add_column(sa.Column('mfa_last_step', sa.BigInteger(), nullable=True))

    op.create_table(
        'subscriptions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('razorpay_subscription_id', sa.String(length=64), nullable=False),
        sa.Column('plan_key', sa.String(length=48), nullable=False),
        sa.Column('razorpay_plan_id', sa.String(length=64), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=24), nullable=False),
        sa.Column('current_start', sa.DateTime(), nullable=True),
        sa.Column('current_end', sa.DateTime(), nullable=True),
        sa.Column('short_url', sa.String(length=255), nullable=True),
        sa.Column('last_event_at', sa.BigInteger(), nullable=True),
        sa.Column('created_by_user_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('razorpay_subscription_id', name='uq_subscriptions_razorpay_id'),
    )
    op.create_index('ix_subscriptions_organization_id', 'subscriptions', ['organization_id'])

    op.create_table(
        'billing_events',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('razorpay_event_id', sa.String(length=64), nullable=False),
        sa.Column('event', sa.String(length=48), nullable=False),
        sa.Column('razorpay_subscription_id', sa.String(length=64), nullable=True),
        sa.Column('applied', sa.Boolean(), nullable=False),
        sa.Column('received_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('razorpay_event_id', name='uq_billing_events_razorpay_event_id'),
    )
    op.create_index('ix_billing_events_organization_id', 'billing_events', ['organization_id'])


def downgrade():
    op.drop_index('ix_billing_events_organization_id', table_name='billing_events')
    op.drop_table('billing_events')
    op.drop_index('ix_subscriptions_organization_id', table_name='subscriptions')
    op.drop_table('subscriptions')
    # encrypted secrets do not fit the old column: MFA has to be set up again after a downgrade
    op.execute("UPDATE users SET mfa_secret = NULL, mfa_enabled = 0 WHERE length(mfa_secret) > 64")
    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_column('mfa_last_step')
        batch_op.alter_column('mfa_secret', existing_type=sa.String(length=255), type_=sa.String(length=64),
                              existing_nullable=True)
