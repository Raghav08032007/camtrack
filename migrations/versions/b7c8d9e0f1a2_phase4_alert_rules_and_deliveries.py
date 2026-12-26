"""Phase 4: alert rules, the alert delivery log, and the shop's time zone and report hour.

Every existing shop gets one default rule that keeps today's behaviour: every alert at medium or above goes to
every enabled channel.

Revision ID: b7c8d9e0f1a2
Revises: a6b7c8d9e0f1
Create Date: 2026-12-24

"""
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b7c8d9e0f1a2'
down_revision = 'a6b7c8d9e0f1'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('organizations') as batch_op:
        batch_op.add_column(sa.Column('timezone', sa.String(length=64), nullable=False, server_default='Asia/Kolkata'))
        batch_op.add_column(sa.Column('quiet_hours_allow_high', sa.Boolean(), nullable=False, server_default=sa.true()))
        batch_op.add_column(sa.Column('report_hour', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('last_daily_report_on', sa.Date(), nullable=True))
        batch_op.add_column(sa.Column('last_weekly_report_on', sa.Date(), nullable=True))

    rules = op.create_table(
        'alert_rules',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('event_types', sa.JSON(), nullable=False),
        sa.Column('camera_ids', sa.JSON(), nullable=False),
        sa.Column('zone_ids', sa.JSON(), nullable=False),
        sa.Column('min_severity', sa.String(length=16), nullable=False),
        sa.Column('schedule_json', sa.JSON(), nullable=False),
        sa.Column('min_count', sa.Integer(), nullable=False),
        sa.Column('window_minutes', sa.Integer(), nullable=False),
        sa.Column('field', sa.String(length=48), nullable=True),
        sa.Column('field_min', sa.Float(), nullable=True),
        sa.Column('cooldown_seconds', sa.Integer(), nullable=False),
        sa.Column('channel_ids', sa.JSON(), nullable=False),
        sa.Column('send_in_quiet_hours', sa.Boolean(), nullable=False),
        sa.Column('is_default', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_alert_rules_organization_id', 'alert_rules', ['organization_id'])

    op.create_table(
        'alert_deliveries',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('event_id', sa.Integer(), sa.ForeignKey('events.id', ondelete='CASCADE'), nullable=True),
        sa.Column('rule_id', sa.Integer(), sa.ForeignKey('alert_rules.id', ondelete='SET NULL'), nullable=True),
        sa.Column('rule_name', sa.String(length=120), nullable=True),
        sa.Column('channel_id', sa.Integer(), sa.ForeignKey('alert_channels.id', ondelete='SET NULL'), nullable=True),
        sa.Column('channel_type', sa.String(length=24), nullable=True),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('reason', sa.String(length=48), nullable=True),
        sa.Column('text', sa.Text(), nullable=True),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('next_attempt_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('sent_at', sa.DateTime(), nullable=True),
        sa.Column('latency_s', sa.Float(), nullable=True),
        sa.Column('send_ms', sa.Float(), nullable=True),
        sa.Column('provider_ref', sa.String(length=64), nullable=True),
        sa.Column('error', sa.String(length=255), nullable=True),
    )
    op.create_index('ix_alert_deliveries_organization_id', 'alert_deliveries', ['organization_id'])
    op.create_index('ix_alert_deliveries_event_id', 'alert_deliveries', ['event_id'])
    op.create_index('ix_alert_deliveries_rule_id', 'alert_deliveries', ['rule_id'])
    op.create_index('ix_alert_deliveries_created_at', 'alert_deliveries', ['created_at'])
    op.create_index('ix_alert_deliveries_due', 'alert_deliveries', ['status', 'next_attempt_at'])

    conn = op.get_bind()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    org_ids = [row[0] for row in conn.execute(sa.text('SELECT id FROM organizations'))]
    if org_ids:
        op.bulk_insert(rules, [{
            'organization_id': oid, 'name': 'Every alert at medium or above', 'enabled': True,
            'event_types': ['*'], 'camera_ids': [], 'zone_ids': [], 'min_severity': 'medium', 'schedule_json': {},
            'min_count': 1, 'window_minutes': 10, 'field': None, 'field_min': None, 'cooldown_seconds': 0,
            'channel_ids': [], 'send_in_quiet_hours': False, 'is_default': True, 'created_at': now, 'updated_at': now,
        } for oid in org_ids])


def downgrade():
    op.drop_index('ix_alert_deliveries_due', table_name='alert_deliveries')
    op.drop_index('ix_alert_deliveries_created_at', table_name='alert_deliveries')
    op.drop_index('ix_alert_deliveries_rule_id', table_name='alert_deliveries')
    op.drop_index('ix_alert_deliveries_event_id', table_name='alert_deliveries')
    op.drop_index('ix_alert_deliveries_organization_id', table_name='alert_deliveries')
    op.drop_table('alert_deliveries')
    op.drop_index('ix_alert_rules_organization_id', table_name='alert_rules')
    op.drop_table('alert_rules')
    with op.batch_alter_table('organizations') as batch_op:
        batch_op.drop_column('last_weekly_report_on')
        batch_op.drop_column('last_daily_report_on')
        batch_op.drop_column('report_hour')
        batch_op.drop_column('quiet_hours_allow_high')
        batch_op.drop_column('timezone')
