"""Explicit store-level permissions for operators and viewers."""

from alembic import op
from sqlalchemy import Column, ForeignKeyConstraint, String, Uuid

revision = "0004_store_assignments"
down_revision = "0003_video_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "store_assignments",
        Column("tenant_id", Uuid(), primary_key=True),
        Column("store_id", Uuid(), primary_key=True),
        Column("issuer", String(512), primary_key=True),
        Column("subject", String(255), primary_key=True),
        ForeignKeyConstraint(
            ["tenant_id", "store_id"],
            ["stores.tenant_id", "stores.store_id"],
            name="fk_assignment_store",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "issuer", "subject"],
            ["memberships.tenant_id", "memberships.issuer", "memberships.subject"],
            name="fk_assignment_membership",
            ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    op.drop_table("store_assignments")
