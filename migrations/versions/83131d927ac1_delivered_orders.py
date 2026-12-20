"""POS/KDS source order delivery records."""
from alembic import op
import sqlalchemy as sa
revision = '83131d927ac1'
down_revision = '5f464e57a1c0'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('delivered_orders', sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('organization_id',sa.Integer(),sa.ForeignKey('organizations.id',ondelete='CASCADE'),nullable=False),
        sa.Column('site_id',sa.Integer(),sa.ForeignKey('sites.id',ondelete='CASCADE'),nullable=False),
        sa.Column('order_id',sa.String(100),nullable=False), sa.Column('accepted_at',sa.DateTime(),nullable=False),
        sa.Column('delivered_at',sa.DateTime(),nullable=False),sa.Column('imported_at',sa.DateTime(),nullable=False),
        sa.UniqueConstraint('organization_id','site_id','order_id',name='uq_delivered_order_site'))
    for col in ('organization_id','site_id','delivered_at'):
        op.create_index('ix_delivered_orders_'+col,'delivered_orders',[col])


def downgrade():
    op.drop_table('delivered_orders')
