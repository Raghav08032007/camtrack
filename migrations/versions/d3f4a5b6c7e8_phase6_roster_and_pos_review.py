"""Phase 6: add staff_members, shift_check_ins, and PosException human-review columns."""
from alembic import op
import sqlalchemy as sa

revision = "d3f4a5b6c7e8"
down_revision = "c2e3f4a5b6d7"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("pos_exceptions", sa.Column("review_status", sa.String(length=24), nullable=False, server_default="pending_review"))
    op.add_column("pos_exceptions", sa.Column("review_notes", sa.String(length=255), nullable=True))
    op.add_column("pos_exceptions", sa.Column("reviewed_at", sa.DateTime(), nullable=True))

    op.create_table(
        "staff_members",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("site_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("badge_code", sa.String(length=64), nullable=False),
        sa.Column("assigned_zone_type", sa.String(length=32), nullable=False, server_default="counter"),
        sa.Column("consent_granted", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("consent_recorded_at", sa.DateTime(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_staff_members_organization_id", "staff_members", ["organization_id"], unique=False)

    op.create_table(
        "shift_check_ins",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("staff_id", sa.Integer(), nullable=False),
        sa.Column("site_id", sa.Integer(), nullable=True),
        sa.Column("camera_id", sa.Integer(), nullable=True),
        sa.Column("method", sa.String(length=24), nullable=False, server_default="badge"),
        sa.Column("checked_in_at", sa.DateTime(), nullable=False),
        sa.Column("checked_out_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["camera_id"], ["cameras.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["staff_id"], ["staff_members.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_shift_check_ins_organization_id", "shift_check_ins", ["organization_id"], unique=False)
    op.create_index("ix_shift_check_ins_staff_id", "shift_check_ins", ["staff_id"], unique=False)


def downgrade():
    op.drop_table("shift_check_ins")
    op.drop_table("staff_members")
    op.drop_column("pos_exceptions", "reviewed_at")
    op.drop_column("pos_exceptions", "review_notes")
    op.drop_column("pos_exceptions", "review_status")
