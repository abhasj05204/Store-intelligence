"""Central metadata for tenant-scoped store and camera configuration."""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    MetaData,
    String,
    Table,
    Uuid,
    true,
)

metadata = MetaData()

organizations = Table(
    "organizations",
    metadata,
    Column("tenant_id", Uuid(), primary_key=True),
    Column("name", String(200), nullable=False),
)

stores = Table(
    "stores",
    metadata,
    Column("tenant_id", Uuid(), ForeignKey("organizations.tenant_id"), primary_key=True),
    Column("store_id", Uuid(), primary_key=True),
    Column("name", String(200), nullable=False),
    Column("timezone", String(64), nullable=False),
)

cameras = Table(
    "cameras",
    metadata,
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
