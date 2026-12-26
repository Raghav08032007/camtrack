"""Phase 13: pilot enrolments, weekly pilot check-ins and per-day app use during a pilot.

Revision ID: c4d5e6f7a8b9
Revises: b3c4d5e6f7a8
Create Date: 2026-12-26

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c4d5e6f7a8b9'
down_revision = 'b3c4d5e6f7a8'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'pilot_enrollments',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('shop_code', sa.String(length=16), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('planned_days', sa.Integer(), nullable=False),
        sa.Column('ended_at', sa.DateTime(), nullable=True),
        sa.Column('consent_version', sa.String(length=16), nullable=False),
        sa.Column('consented_by_user_id', sa.Integer(), nullable=True),
        sa.UniqueConstraint('shop_code', name='uq_pilot_enrollments_shop_code'),
    )
    op.create_index('ix_pilot_enrollments_organization_id', 'pilot_enrollments', ['organization_id'])

    op.create_table(
        'pilot_checkins',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('enrollment_id', sa.Integer(), sa.ForeignKey('pilot_enrollments.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('usefulness', sa.Integer(), nullable=False),
        sa.Column('would_pay', sa.String(length=8), nullable=False),
        sa.Column('monthly_price_inr', sa.Integer(), nullable=True),
        sa.Column('comment', sa.String(length=1000), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_pilot_checkins_organization_id', 'pilot_checkins', ['organization_id'])
    op.create_index('ix_pilot_checkins_enrollment_id', 'pilot_checkins', ['enrollment_id'])

    op.create_table(
        'pilot_activity',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('feature_id', sa.String(length=48), nullable=False),
        sa.UniqueConstraint('organization_id', 'user_id', 'day', 'feature_id', name='uq_pilot_activity'),
    )
    op.create_index('ix_pilot_activity_organization_id', 'pilot_activity', ['organization_id'])


def downgrade():
    op.drop_index('ix_pilot_activity_organization_id', table_name='pilot_activity')
    op.drop_table('pilot_activity')
    op.drop_index('ix_pilot_checkins_enrollment_id', table_name='pilot_checkins')
    op.drop_index('ix_pilot_checkins_organization_id', table_name='pilot_checkins')
    op.drop_table('pilot_checkins')
    op.drop_index('ix_pilot_enrollments_organization_id', table_name='pilot_enrollments')
    op.drop_table('pilot_enrollments')
