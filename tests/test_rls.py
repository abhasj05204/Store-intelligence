"""Exercise RLS with a real, non-owner database login."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import delete, insert, select
from sqlalchemy.exc import DBAPIError

from services.api.src.app.db.engine import postgres_engine
from services.api.src.app.db.schema import memberships, organizations, stores
from services.api.src.app.security.db_scope import (
    identity_scope,
    require_restricted_role,
    tenant_scope,
)
from services.api.src.app.security.oidc import Identity


@pytest.mark.asyncio
async def test_rls_denies_unscoped_reads_and_cross_tenant_writes():
    url = os.environ.get("TEST_POSTGRES_URL")
    if not url:
        pytest.skip("requires a disposable PostgreSQL integration database")
    api_url = os.environ.get("TEST_API_POSTGRES_URL")
    if not api_url:
        pytest.fail("restricted API integration login required")
    admin = postgres_engine(url)
    api = postgres_engine(api_url)
    a, b = uuid4(), uuid4()
    identity = Identity("https://example.invalid", "rls-owner")
    try:
        async with admin.begin() as conn:
            await conn.execute(
                insert(organizations),
                [{"tenant_id": a, "name": "A"}, {"tenant_id": b, "name": "B"}],
            )
            await conn.execute(
                insert(memberships).values(
                    tenant_id=a, issuer=identity.issuer, subject=identity.subject, role="owner"
                )
            )
            for tenant in (a, b):
                await conn.execute(
                    insert(stores).values(
                        tenant_id=tenant, store_id=uuid4(), name="Store", timezone="UTC"
                    )
                )
            with pytest.raises(RuntimeError, match="restricted"):
                await require_restricted_role(conn)
        async with api.begin() as conn:
            await require_restricted_role(conn)
            assert not (await conn.execute(select(stores))).all()
            await identity_scope(conn, identity)
            assert (await conn.execute(select(organizations.c.tenant_id))).scalars().all() == [a]
            await tenant_scope(conn, a)
            assert (await conn.execute(select(stores.c.tenant_id))).scalars().all() == [a]
            with pytest.raises(DBAPIError):
                async with conn.begin_nested():
                    await conn.execute(
                        insert(stores).values(
                            tenant_id=b, store_id=uuid4(), name="Wrong", timezone="UTC"
                        )
                    )
        # Transaction-local values do not survive pool checkout.
        async with api.begin() as conn:
            assert not (await conn.execute(select(stores))).all()
            assert not (await conn.execute(select(organizations))).all()
    finally:
        await api.dispose()
        async with admin.begin() as conn:
            for table in (stores, memberships, organizations):
                await conn.execute(delete(table).where(table.c.tenant_id.in_([a, b])))
        await admin.dispose()
