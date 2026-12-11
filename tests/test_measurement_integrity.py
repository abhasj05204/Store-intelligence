"""Regression tests for the D03 measurement contract."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio

from packages.contracts.src.contracts.models import StoreEvent
from services.api.src.app.anomalies import get_anomalies
from services.api.src.app.funnel import get_store_funnel
from services.api.src.app.ingestion import get_db, ingest_events, init_db
from services.api.src.app.metrics import get_store_heatmap, get_store_metrics


def event(kind="ENTRY", visitor="v1", at=None, **extra):
    fields = {
        "event_id": str(uuid4()),
        "store_id": "test-store",
        "camera_id": "camera-1",
        "visitor_id": visitor,
        "event_type": kind,
        "timestamp": at or datetime.now(UTC),
        "is_staff": False,
        "confidence": 0.9,
        "metadata": {},
    }
    fields.update(extra)
    return StoreEvent.model_validate(fields)


@pytest_asyncio.fixture
async def database(tmp_path):
    path = str(tmp_path / "measurements.db")
    await init_db(path)
    return path


@pytest.mark.asyncio
async def test_concurrent_retry_creates_one_event_and_session(database):
    record = event()
    results = await asyncio.gather(
        ingest_events([record], db_path=database),
        ingest_events([record], db_path=database),
    )
    assert sum(r["accepted"] for r in results) == 1
    assert sum(r["duplicates"] for r in results) == 1
    assert all(not r["errors"] for r in results)
    async with get_db(database) as db:
        for table in ("events", "sessions"):
            cursor = await db.execute(f"SELECT COUNT(*) FROM {table}")
            assert (await cursor.fetchone())[0] == 1


@pytest.mark.asyncio
async def test_open_session_not_duplicated_or_closed_by_earlier_exit(database):
    start = datetime.now(UTC)
    result = await ingest_events(
        [
            event(at=start),
            event("REENTRY", at=start),
            event("EXIT", at=start - timedelta(seconds=2)),
        ],
        db_path=database,
    )
    assert result["accepted"] == 3
    async with get_db(database) as db:
        cursor = await db.execute("SELECT COUNT(*), COUNT(exit_time) FROM sessions")
        assert tuple(await cursor.fetchone()) == (1, 0)


@pytest.mark.asyncio
async def test_missing_purchase_attribution_remains_unknown(database):
    now = datetime.now(UTC)
    async with get_db(database) as db:
        await db.execute(
            "INSERT INTO pos_transactions VALUES (?, ?, ?, ?)",
            ("pos-1", "test-store", now.strftime("%Y-%m-%d %H:%M:%S"), 500),
        )
        await db.commit()
    await ingest_events(
        [
            event(visitor="a"),
            event(visitor="b"),
            event("BILLING_QUEUE_JOIN", visitor="a", zone_id="BILLING"),
            event("BILLING_QUEUE_JOIN", visitor="b", zone_id="BILLING"),
        ],
        db_path=database,
    )
    async with get_db(database) as db:
        cursor = await db.execute("SELECT SUM(converted) FROM sessions")
        assert (await cursor.fetchone())[0] == 0
        assert (await get_store_metrics("test-store", db)).conversion_rate is None
        funnel = await get_store_funnel("test-store", db)
        assert funnel.purchase_count is None
        assert "billing_to_purchase" not in funnel.dropoff_percentages
        assert funnel.billing_queue_count == 0  # no prior observed zone
        assert not any(a.type == "CONVERSION_DROP" for a in await get_anomalies("test-store", db))


@pytest.mark.asyncio
async def test_repeated_and_orphan_queue_events_do_not_inflate_ratio(database):
    now = datetime.now(UTC)
    await ingest_events(
        [
            event("BILLING_QUEUE_JOIN", visitor="a", at=now),
            event("BILLING_QUEUE_JOIN", visitor="a", at=now),
            event("BILLING_QUEUE_ABANDON", visitor="a", at=now),
            event("BILLING_QUEUE_ABANDON", visitor="a", at=now),
            event("BILLING_QUEUE_ABANDON", visitor="orphan", at=now),
            event("BILLING_QUEUE_JOIN", visitor="b", at=now),
            event("EXIT", visitor="b", at=now),
        ],
        db_path=database,
    )
    async with get_db(database) as db:
        metrics = await get_store_metrics("test-store", db)
        assert metrics.queue_depth == 0
        assert metrics.abandonment_rate == 0.5


@pytest.mark.asyncio
async def test_dwell_heartbeats_do_not_count_as_zone_visits(database):
    await ingest_events(
        [
            event("ZONE_ENTER", zone_id="A", dwell_ms=0),
            event("ZONE_DWELL", zone_id="A", dwell_ms=30000),
            event("ZONE_DWELL", zone_id="A", dwell_ms=60000),
            event("ZONE_EXIT", zone_id="A", dwell_ms=90000),
        ],
        db_path=database,
    )
    async with get_db(database) as db:
        heatmap = await get_store_heatmap("test-store", db)
        assert len(heatmap.zones) == 1
        assert heatmap.zones[0].visit_frequency == 1
        assert heatmap.zones[0].avg_dwell_ms == 90000
        assert (await get_store_metrics("test-store", db)).avg_dwell_per_zone == {"A": 90000.0}


@pytest.mark.asyncio
async def test_missing_observations_are_not_dead_zone_alarm(database):
    async with get_db(database) as db:
        assert await get_anomalies("test-store", db) == []
