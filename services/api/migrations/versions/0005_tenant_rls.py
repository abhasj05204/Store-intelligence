"""Database-enforced tenant context for the restricted API role."""

from alembic import op

revision = "0005_tenant_rls"
down_revision = "0004_store_assignments"
branch_labels = None
depends_on = None

TABLES = (
    "stores",
    "cameras",
    "detection_events",
    "pos_transactions",
    "video_jobs",
    "store_assignments",
)
TENANT = "NULLIF(current_setting('retail.tenant_id', true), '')::uuid"
IDENTITY = (
    "issuer = current_setting('retail.issuer', true) "
    "AND subject = current_setting('retail.subject', true)"
)


def upgrade() -> None:
    for table in (*TABLES, "memberships", "organizations"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    for table in TABLES:
        op.execute(
            f"CREATE POLICY tenant_context ON {table} "
            f"USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})"
        )
    op.execute(
        "CREATE POLICY membership_context ON memberships FOR SELECT "
        f"USING (({IDENTITY}) OR tenant_id = {TENANT})"
    )
    op.execute(
        "CREATE POLICY organization_context ON organizations FOR SELECT USING ("
        "EXISTS (SELECT 1 FROM memberships m WHERE m.tenant_id = organizations.tenant_id "
        "AND m.issuer = current_setting('retail.issuer', true) "
        "AND m.subject = current_setting('retail.subject', true)))"
    )


def downgrade() -> None:
    op.execute("DROP POLICY organization_context ON organizations")
    op.execute("DROP POLICY membership_context ON memberships")
    for table in TABLES:
        op.execute(f"DROP POLICY tenant_context ON {table}")
    for table in (*TABLES, "memberships", "organizations"):
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
