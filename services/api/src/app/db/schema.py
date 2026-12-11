"""Central metadata for tenant-scoped store and camera configuration."""

from __future__ import annotations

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
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    func,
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


memberships = Table(
    "memberships",
    metadata,
    Column("tenant_id", Uuid(), ForeignKey("organizations.tenant_id"), primary_key=True),
    Column("issuer", String(512), primary_key=True),
    Column("subject", String(255), primary_key=True),
    Column("role", String(20), nullable=False),
    CheckConstraint("role IN ('owner', 'admin', 'operator', 'viewer')", name="ck_membership_role"),
)

detection_events = Table(
    "detection_events",
    metadata,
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

pos_transactions = Table(
    "pos_transactions",
    metadata,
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


camera_calibrations = Table(
    "camera_calibrations",
    metadata,
    Column("tenant_id", Uuid(), primary_key=True),
    Column("store_id", Uuid(), primary_key=True),
    Column("camera_id", Uuid(), primary_key=True),
    Column("calibration_id", Uuid(), primary_key=True),
    Column("entry_line_y", Float(), nullable=False),
    Column("inbound_direction", String(4), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ForeignKeyConstraint(
        ["tenant_id", "store_id", "camera_id"],
        ["cameras.tenant_id", "cameras.store_id", "cameras.camera_id"],
        name="fk_calibration_camera",
    ),
    CheckConstraint("entry_line_y > 0 AND entry_line_y < 1", name="ck_calibration_line"),
    CheckConstraint("inbound_direction IN ('up', 'down')", name="ck_calibration_direction"),
)


video_jobs = Table(
    "video_jobs",
    metadata,
    Column("job_id", Uuid(), primary_key=True),
    Column("tenant_id", Uuid(), nullable=False),
    Column("store_id", Uuid(), nullable=False),
    Column("camera_id", Uuid(), nullable=False),
    Column("clip_sha256", String(64), nullable=False),
    Column("calibration_id", Uuid()),
    Column("inbound_direction", String(4), nullable=False, server_default="up"),
    Column("clip_start", DateTime(timezone=True), nullable=False),
    Column("entry_line_y", Float(), nullable=False),
    Column("status", String(16), nullable=False),
    Column("attempts", Integer(), nullable=False, server_default="0"),
    Column("lease_token", Uuid()),
    Column("lease_until", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("finished_at", DateTime(timezone=True)),
    Column("frames_processed", Integer()),
    Column("duration_ms", Integer()),
    Column("events_emitted", Integer()),
    Column("error_code", String(64)),
    ForeignKeyConstraint(
        ["tenant_id", "store_id", "camera_id"],
        ["cameras.tenant_id", "cameras.store_id", "cameras.camera_id"],
        name="fk_video_job_camera",
    ),
    ForeignKeyConstraint(
        ["tenant_id", "store_id", "camera_id", "calibration_id"],
        [
            "camera_calibrations.tenant_id",
            "camera_calibrations.store_id",
            "camera_calibrations.camera_id",
            "camera_calibrations.calibration_id",
        ],
        name="fk_video_job_calibration",
    ),
    CheckConstraint("inbound_direction IN ('up', 'down')", name="ck_video_job_direction"),
    UniqueConstraint(
        "tenant_id",
        "store_id",
        "camera_id",
        "clip_sha256",
        "clip_start",
        name="uq_video_job_clip",
    ),
    CheckConstraint("entry_line_y > 0 AND entry_line_y < 1", name="ck_video_job_line"),
    CheckConstraint("attempts >= 0 AND attempts <= 3", name="ck_video_job_attempts"),
    CheckConstraint(
        "duration_ms IS NULL OR (duration_ms > 0 AND duration_ms <= 300000)",
        name="ck_video_job_duration",
    ),
    CheckConstraint(
        "status IN ('queued', 'running', 'succeeded', 'failed')", name="ck_video_job_status"
    ),
    CheckConstraint(
        "(status = 'running' AND lease_token IS NOT NULL AND lease_until IS NOT NULL) "
        "OR (status <> 'running' AND lease_token IS NULL AND lease_until IS NULL)",
        name="ck_video_job_lease",
    ),
    Index("ix_video_jobs_claim", "status", "created_at"),
    Index("ix_video_jobs_tenant_store", "tenant_id", "store_id", "created_at"),
)


store_assignments = Table(
    "store_assignments",
    metadata,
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
