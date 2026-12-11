"""Integration checks against a disposable migrated PostgreSQL database."""

from __future__ import annotations

import os
from uuid import uuid4

import pytest
from sqlalchemy import delete, insert, select
from sqlalchemy.exc import IntegrityError

from services.api.src.app.db.engine import postgres_engine
from services.api.src.app.db.schema import cameras, organizations, stores


def test_reject_implicit_or_non_postgres_configuration(monkeypatch):
    monkeypatch.delenv("POSTGRES_URL", raising=False)
    with pytest.raises(ValueError, match="required"):
        postgres_engine()
    with pytest.raises(ValueError, match="asyncpg"):
        postgres_engine("sqlite:///test.db")


@pytest.mark.asyncio
async def test_tenant_scoped_camera_foreign_key():
    url = os.environ.get("TEST_POSTGRES_URL")
    if not url:
        pytest.skip("requires a disposable PostgreSQL integration database")
    engine = postgres_engine(url)
    tenant_a, tenant_b, store, camera = (uuid4() for _ in range(4))
    try:
        async with engine.begin() as conn:
            await conn.execute(
                insert(organizations),
                [
                    {"tenant_id": tenant_a, "name": "A"},
                    {"tenant_id": tenant_b, "name": "B"},
                ],
            )
            await conn.execute(
                insert(stores).values(
                    tenant_id=tenant_a,
                    store_id=store,
                    name="Pilot store",
                    timezone="Asia/Kolkata",
                )
            )
            await conn.execute(
                insert(cameras).values(
                    tenant_id=tenant_a, store_id=store, camera_id=camera, name="Entrance"
                )
            )
            assert (await conn.execute(select(cameras.c.camera_id))).scalar_one() == camera
            with pytest.raises(IntegrityError):
                async with conn.begin_nested():
                    await conn.execute(
                        insert(cameras).values(
                            tenant_id=tenant_b,
                            store_id=store,
                            camera_id=uuid4(),
                            name="Invalid cross-tenant reference",
                        )
                    )
            await conn.execute(delete(cameras).where(cameras.c.tenant_id == tenant_a))
            await conn.execute(delete(stores).where(stores.c.tenant_id == tenant_a))
            await conn.execute(
                delete(organizations).where(organizations.c.tenant_id.in_([tenant_a, tenant_b]))
            )
    finally:
        await engine.dispose()
