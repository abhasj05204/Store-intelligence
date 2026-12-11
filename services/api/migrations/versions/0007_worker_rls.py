"""Allow the trusted worker only the table operations needed for video jobs."""

from alembic import op

revision = "0007_worker_rls"
down_revision = "0006_camera_calibrations"
branch_labels = None
depends_on = None

WORKER = (
    "EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'retail_worker' "
    "AND pg_has_role(current_user, oid, 'USAGE'))"
)
READ_TABLES = ("stores", "cameras", "camera_calibrations", "video_jobs", "detection_events")


def upgrade() -> None:
    for table in READ_TABLES:
        op.execute(f"CREATE POLICY worker_read ON {table} FOR SELECT USING ({WORKER})")
    for table in ("video_jobs", "detection_events"):
        op.execute(f"CREATE POLICY worker_insert ON {table} FOR INSERT WITH CHECK ({WORKER})")
    op.execute(
        f"CREATE POLICY worker_update ON video_jobs FOR UPDATE "
        f"USING ({WORKER}) WITH CHECK ({WORKER})"
    )


def downgrade() -> None:
    op.execute("DROP POLICY worker_update ON video_jobs")
    for table in ("video_jobs", "detection_events"):
        op.execute(f"DROP POLICY worker_insert ON {table}")
    for table in READ_TABLES:
        op.execute(f"DROP POLICY worker_read ON {table}")
