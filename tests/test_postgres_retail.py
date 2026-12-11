"""Test tenant scoping, transactional replay and exact retail aggregates."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, insert

from packages.contracts.src.contracts.business import Observation, SaleRecord
from services.api.src.app.db.engine import postgres_engine
from services.api.src.app.db.retail import (
    MissingStore,
    ReplayConflict,
    import_sales,
    ingest_observations,
    observed_metrics,
)
from services.api.src.app.db.schema import (
    cameras,
    detection_events,
    organizations,
    pos_transactions,
    stores,
)


@pytest_asyncio.fixture
async def retail_db():
    url = os.environ.get("TEST_POSTGRES_URL")
    if not url:
        pytest.skip("requires a disposable PostgreSQL integration database")
    engine = postgres_engine(url)
    tenant, other, store, camera = (uuid4() for _ in range(4))
    try:
        async with engine.begin() as conn:
            await conn.execute(
                insert(organizations),
                [
                    {"tenant_id": tenant, "name": "Retail A"},
                    {"tenant_id": other, "name": "Retail B"},
                ],
            )
            await conn.execute(
                insert(stores).values(
                    tenant_id=tenant, store_id=store, name="Test store", timezone="Asia/Kolkata"
                )
            )
            await conn.execute(
                insert(cameras).values(
                    tenant_id=tenant, store_id=store, camera_id=camera, name="Entrance"
                )
            )
        yield engine, tenant, other, store, camera
    finally:
        async with engine.begin() as conn:
            for table in (detection_events, pos_transactions, cameras, stores, organizations):
                await conn.execute(delete(table).where(table.c.tenant_id.in_([tenant, other])))
        await engine.dispose()


@pytest.mark.asyncio
async def test_observed_metrics_and_replay(retail_db):
    engine, tenant, other, store, camera = retail_db
    now = datetime.now(UTC)
    event = Observation(
        event_id=uuid4(),
        camera_id=camera,
        visitor_id="temporary",
        event_type="ENTRY",
        observed_at=now,
        confidence=0.9,
    )
    sale = SaleRecord(external_id="sale-1", occurred_at=now, amount_minor=19999, kind="sale")
    refund = SaleRecord(external_id="refund-1", occurred_at=now, amount_minor=-5000, kind="refund")
    async with engine.begin() as conn:
        assert (await ingest_observations(conn, tenant, store, [event])).accepted == 1
        assert (await ingest_observations(conn, tenant, store, [event])).duplicates == 1
        assert (await import_sales(conn, tenant, store, [sale, refund])).accepted == 2
        assert (await import_sales(conn, tenant, store, [sale])).duplicates == 1
        result = await observed_metrics(
            conn, tenant, store, now - timedelta(seconds=1), now + timedelta(seconds=1)
        )
        assert result.observed_entries == 1
        assert result.sales_count == 1
        assert result.refund_count == 1
        assert result.net_sales_minor == 14999
        assert result.transaction_to_visit_ratio == 1.0
        assert result.conversion_rate is None
        assert not result.coverage_verified
        with pytest.raises(MissingStore):
            await observed_metrics(
                conn, other, store, now - timedelta(seconds=1), now + timedelta(seconds=1)
            )
    async with engine.begin() as conn:
        with pytest.raises(ReplayConflict):
            await import_sales(
                conn, tenant, store, [sale.model_copy(update={"amount_minor": 20000})]
            )
