"""Versioned camera calibration and immutable job snapshot."""

from alembic import op
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKeyConstraint,
    String,
    Uuid,
    func,
)

revision = "0006_camera_calibrations"
down_revision = "0005_tenant_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "camera_calibrations",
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
    op.execute("ALTER TABLE camera_calibrations ENABLE ROW LEVEL SECURITY")
    tenant = "NULLIF(current_setting('retail.tenant_id', true), '')::uuid"
    op.execute(
        "CREATE POLICY tenant_context ON camera_calibrations "
        f"USING (tenant_id = {tenant}) WITH CHECK (tenant_id = {tenant})"
    )
    op.add_column("video_jobs", Column("calibration_id", Uuid()))
    op.add_column(
        "video_jobs", Column("inbound_direction", String(4), nullable=False, server_default="up")
    )
    op.create_foreign_key(
        "fk_video_job_calibration",
        "video_jobs",
        "camera_calibrations",
        ["tenant_id", "store_id", "camera_id", "calibration_id"],
        ["tenant_id", "store_id", "camera_id", "calibration_id"],
    )
    op.create_check_constraint(
        "ck_video_job_direction", "video_jobs", "inbound_direction IN ('up', 'down')"
    )


def downgrade() -> None:
    op.drop_constraint("ck_video_job_direction", "video_jobs", type_="check")
    op.drop_constraint("fk_video_job_calibration", "video_jobs", type_="foreignkey")
    op.drop_column("video_jobs", "inbound_direction")
    op.drop_column("video_jobs", "calibration_id")
    op.drop_table("camera_calibrations")
