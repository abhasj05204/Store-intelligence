"""Initial tenant and store configuration schema."""

from alembic import op
from sqlalchemy import (
    Boolean,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    Uuid,
    true,
)

revision = "0001_tenant_configuration"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        Column("tenant_id", Uuid(), primary_key=True),
        Column("name", String(200), nullable=False),
    )
    op.create_table(
        "stores",
        Column("tenant_id", Uuid(), ForeignKey("organizations.tenant_id"), primary_key=True),
        Column("store_id", Uuid(), primary_key=True),
        Column("name", String(200), nullable=False),
        Column("timezone", String(64), nullable=False),
    )
    op.create_table(
        "cameras",
        Column("tenant_id", Uuid(), primary_key=True),
        Column("store_id", Uuid(), primary_key=True),
        Column("camera_id", Uuid(), primary_key=True),
        Column("name", String(200), nullable=False),
        Column("enabled", Boolean(), nullable=False, server_default=true()),
        ForeignKeyConstraint(
            ["tenant_id", "store_id"],
            ["stores.tenant_id", "stores.store_id"],
            name="fk_camera_store",
        ),
    )


def downgrade() -> None:
    op.drop_table("cameras")
    op.drop_table("stores")
    op.drop_table("organizations")
