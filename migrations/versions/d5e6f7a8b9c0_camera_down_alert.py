"""Camera down alert: when a camera was first seen down, and when its owner was told.

Revision ID: d5e6f7a8b9c0
Revises: c4d5e6f7a8b9
Create Date: 2026-12-29

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd5e6f7a8b9c0'
down_revision = 'c4d5e6f7a8b9'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('cameras', sa.Column('down_seen_at', sa.DateTime(), nullable=True))
    op.add_column('cameras', sa.Column('down_alerted_at', sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column('cameras', 'down_alerted_at')
    op.drop_column('cameras', 'down_seen_at')
