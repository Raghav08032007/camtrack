"""Phase 8: the owner's business profile (goals and what each camera sees), used by the advisor.

Revision ID: d9e0f1a2b3c4
Revises: c8d9e0f1a2b3
Create Date: 2026-12-25

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd9e0f1a2b3c4'
down_revision = 'c8d9e0f1a2b3'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('organizations') as batch_op:
        batch_op.add_column(sa.Column('business_profile', sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table('organizations') as batch_op:
        batch_op.drop_column('business_profile')
