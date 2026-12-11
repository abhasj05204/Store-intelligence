"""Persist nominal decoded duration, independently of camera availability."""

from alembic import op
from sqlalchemy import Column, Integer

revision = "0008_clip_duration"
down_revision = "0007_worker_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("video_jobs", Column("duration_ms", Integer()))
    op.create_check_constraint(
        "ck_video_job_duration",
        "video_jobs",
        "duration_ms IS NULL OR (duration_ms > 0 AND duration_ms <= 300000)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_video_job_duration", "video_jobs", type_="check")
    op.drop_column("video_jobs", "duration_ms")
