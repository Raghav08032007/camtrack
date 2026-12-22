"""Phase 3: persist organization retention policy and floorplan in DB."""
from alembic import op
import sqlalchemy as sa

revision = "c2e3f4a5b6d7"
down_revision = "b1d2e3f4a5c6"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("organizations", sa.Column("retention_days", sa.Integer(), nullable=False, server_default="30"))
    op.add_column("organizations", sa.Column("max_storage_gb", sa.Float(), nullable=False, server_default="50.0"))
    op.add_column("organizations", sa.Column("floorplan_json", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("organizations", "floorplan_json")
    op.drop_column("organizations", "max_storage_gb")
    op.drop_column("organizations", "retention_days")
