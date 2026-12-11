"""Transaction-local context; never derive database scope from unverified claims."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from services.api.src.app.security.oidc import Identity


async def identity_scope(conn: AsyncConnection, identity: Identity) -> None:
    await conn.execute(
        text(
            "SELECT set_config('retail.issuer', :issuer, true), "
            "set_config('retail.subject', :subject, true), "
            "set_config('retail.tenant_id', '', true)"
        ),
        {"issuer": identity.issuer, "subject": identity.subject},
    )


async def tenant_scope(conn: AsyncConnection, tenant_id: UUID) -> None:
    await conn.execute(
        text("SELECT set_config('retail.tenant_id', :tenant, true)"),
        {"tenant": str(tenant_id)},
    )


async def require_restricted_role(conn: AsyncConnection) -> None:
    """Reject privileged login or role membership that could bypass isolation."""
    allowed: bool = (
        await conn.execute(
            text(
                """
                SELECT
                    EXISTS (
                        SELECT 1 FROM pg_roles
                        WHERE rolname = 'retail_api'
                          AND pg_has_role(current_user, oid, 'USAGE')
                    )
                    AND NOT EXISTS (
                        SELECT 1 FROM pg_roles
                        WHERE rolname = 'retail_worker'
                          AND pg_has_role(current_user, oid, 'MEMBER')
                    )
                    AND NOT EXISTS (
                        SELECT 1 FROM pg_roles
                        WHERE (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb)
                          AND pg_has_role(current_user, oid, 'MEMBER')
                    )
                    AND NOT EXISTS (
                        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname = 'public'
                          AND c.relname IN (
                            'organizations', 'memberships', 'stores', 'cameras',
                            'detection_events', 'pos_transactions', 'video_jobs', 'store_assignments',
                            'camera_calibrations'
                          )
                          AND (NOT c.relrowsecurity
                               OR pg_has_role(current_user, c.relowner, 'MEMBER'))
                    )
                    AND (
                        SELECT count(*) FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname = 'public'
                          AND c.relname IN (
                            'organizations', 'memberships', 'stores', 'cameras',
                            'detection_events', 'pos_transactions', 'video_jobs', 'store_assignments',
                            'camera_calibrations'
                          )
                    ) = 9
                """
            )
        )
    ).scalar_one()
    if not allowed:
        raise RuntimeError("central API requires a restricted, non-owner PostgreSQL login and RLS")


async def require_worker_role(conn: AsyncConnection) -> None:
    """Reject privileged and HTTP API logins for the trusted worker."""
    allowed: bool = (
        await conn.execute(
            text(
                """
                SELECT EXISTS (
                    SELECT 1 FROM pg_roles WHERE rolname = 'retail_worker'
                    AND pg_has_role(current_user, oid, 'USAGE')
                )
                AND NOT EXISTS (
                    SELECT 1 FROM pg_roles
                    WHERE (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb
                           OR rolname = 'retail_api')
                    AND pg_has_role(current_user, oid, 'MEMBER')
                )
                AND NOT EXISTS (
                    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public'
                      AND c.relname IN (
                          'organizations', 'memberships', 'stores', 'cameras',
                          'detection_events', 'pos_transactions', 'video_jobs',
                          'store_assignments', 'camera_calibrations'
                      )
                      AND (NOT c.relrowsecurity OR pg_has_role(current_user, c.relowner, 'MEMBER'))
                )
                AND NOT has_table_privilege(current_user, 'public.pos_transactions', 'SELECT')
                AND NOT has_table_privilege(current_user, 'public.memberships', 'SELECT')
                """
            )
        )
    ).scalar_one()
    if not allowed:
        raise RuntimeError("video worker requires a restricted, non-owner worker login")
