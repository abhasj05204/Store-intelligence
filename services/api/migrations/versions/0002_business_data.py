"""Tenant memberships, structured observations and exact POS amounts."""

from alembic import op
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Uuid,
)

revision = "0002_business_data"
down_revision = "0001_tenant_configuration"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "memberships",
        Column("tenant_id", Uuid(), ForeignKey("organizations.tenant_id"), primary_key=True),
        Column("issuer", String(512), primary_key=True),
        Column("subject", String(255), primary_key=True),
        Column("role", String(20), nullable=False),
        CheckConstraint(
            "role IN ('owner', 'admin', 'operator', 'viewer')", name="ck_membership_role"
        ),
    )
    op.create_table(
        "detection_events",
        Column("tenant_id", Uuid(), primary_key=True),
        Column("event_id", Uuid(), primary_key=True),
        Column("store_id", Uuid(), nullable=False),
        Column("camera_id", Uuid(), nullable=False),
        Column("visitor_id", String(128), nullable=False),
        Column("event_type", String(40), nullable=False),
        Column("observed_at", DateTime(timezone=True), nullable=False),
        Column("zone_id", String(128)),
        Column("dwell_ms", BigInteger()),
        Column("is_staff", Boolean(), nullable=False),
        Column("confidence", Float(), nullable=False),
        ForeignKeyConstraint(
            ["tenant_id", "store_id", "camera_id"],
            ["cameras.tenant_id", "cameras.store_id", "cameras.camera_id"],
            name="fk_event_camera",
        ),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_event_confidence"),
        CheckConstraint("dwell_ms IS NULL OR dwell_ms >= 0", name="ck_event_dwell"),
        Index("ix_events_tenant_store_time", "tenant_id", "store_id", "observed_at"),
    )
    op.create_table(
        "pos_transactions",
        Column("tenant_id", Uuid(), primary_key=True),
        Column("store_id", Uuid(), primary_key=True),
        Column("external_id", String(128), primary_key=True),
        Column("occurred_at", DateTime(timezone=True), nullable=False),
        Column("amount_minor", BigInteger(), nullable=False),
        Column("kind", String(12), nullable=False),
        ForeignKeyConstraint(
            ["tenant_id", "store_id"],
            ["stores.tenant_id", "stores.store_id"],
            name="fk_pos_store",
        ),
        CheckConstraint(
            "(kind = 'sale' AND amount_minor > 0) OR (kind = 'refund' AND amount_minor < 0)",
            name="ck_pos_amount_kind",
        ),
        Index("ix_pos_tenant_store_time", "tenant_id", "store_id", "occurred_at"),
    )


def downgrade() -> None:
    op.drop_table("pos_transactions")
    op.drop_table("detection_events")
    op.drop_table("memberships")
