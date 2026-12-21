"""Phase 1: add single-use hashed pairing_codes table for edge agent onboarding."""
from alembic import op
import sqlalchemy as sa

revision = "b1d2e3f4a5c6"
down_revision = "a0c1e2d3f4b5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pairing_codes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("site_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.Column("edge_agent_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["edge_agent_id"], ["edge_agents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pairing_codes_organization_id", "pairing_codes", ["organization_id"], unique=False)
    op.create_index("ix_pairing_codes_site_id", "pairing_codes", ["site_id"], unique=False)
    op.create_index("ix_pairing_codes_code_hash", "pairing_codes", ["code_hash"], unique=True)


def downgrade():
    op.drop_table("pairing_codes")
