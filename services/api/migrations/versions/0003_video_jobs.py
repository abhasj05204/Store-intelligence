"""Durable recorded-video processing queue."""

from alembic import op
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)

revision = "0003_video_jobs"
down_revision = "0002_business_data"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "video_jobs",
        Column("job_id", Uuid(), primary_key=True),
        Column("tenant_id", Uuid(), nullable=False),
        Column("store_id", Uuid(), nullable=False),
        Column("camera_id", Uuid(), nullable=False),
        Column("clip_sha256", String(64), nullable=False),
        Column("clip_start", DateTime(timezone=True), nullable=False),
        Column("entry_line_y", Float(), nullable=False),
        Column("status", String(16), nullable=False),
        Column("attempts", Integer(), nullable=False, server_default="0"),
        Column("lease_token", Uuid()),
        Column("lease_until", DateTime(timezone=True)),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("finished_at", DateTime(timezone=True)),
        Column("frames_processed", Integer()),
        Column("events_emitted", Integer()),
        Column("error_code", String(64)),
        ForeignKeyConstraint(
            ["tenant_id", "store_id", "camera_id"],
            ["cameras.tenant_id", "cameras.store_id", "cameras.camera_id"],
            name="fk_video_job_camera",
        ),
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


def downgrade() -> None:
    op.drop_table("video_jobs")
