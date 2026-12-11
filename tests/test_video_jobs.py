"""Database integration checks for durable video jobs."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import DBAPIError

from packages.contracts.src.contracts.business import Observation
from services.api.src.app.db.coverage import recorded_coverage
from services.api.src.app.db.engine import postgres_engine
from services.api.src.app.db.retail import ReplayConflict
from services.api.src.app.db.schema import (
    camera_calibrations,
    cameras,
    detection_events,
    organizations,
    pos_transactions,
    stores,
    video_jobs,
)
from services.api.src.app.db.video_jobs import LeaseLost, claim, complete, enqueue, fail
from services.api.src.app.security.db_scope import require_worker_role
from services.worker.video import stage_clip, work_once

DIGEST = "a" * 64


@pytest_asyncio.fixture
async def queue_db():
    url = os.environ.get("TEST_POSTGRES_URL")
    if not url:
        pytest.skip("requires a disposable PostgreSQL integration database")
    engine = postgres_engine(url)
    tenant, store, camera = uuid4(), uuid4(), uuid4()
    try:
        async with engine.begin() as conn:
            await conn.execute(insert(organizations).values(tenant_id=tenant, name="Test"))
            await conn.execute(
                insert(stores).values(
                    tenant_id=tenant, store_id=store, name="Test", timezone="Asia/Kolkata"
                )
            )
            await conn.execute(
                insert(cameras).values(
                    tenant_id=tenant, store_id=store, camera_id=camera, name="Entrance"
                )
            )
        yield engine, tenant, store, camera
    finally:
        async with engine.begin() as conn:
            for table in (
                video_jobs,
                detection_events,
                camera_calibrations,
                cameras,
                stores,
                organizations,
            ):
                await conn.execute(delete(table).where(table.c.tenant_id == tenant))
        await engine.dispose()


@pytest.mark.asyncio
async def test_job_deduplication_concurrent_claim_and_atomic_completion(queue_db):
    engine, tenant, store, camera = queue_db
    stamp = datetime.now(UTC)
    async with engine.begin() as conn:
        job_id = await enqueue(conn, tenant, store, camera, DIGEST, stamp, 0.5)
        assert await enqueue(conn, tenant, store, camera, DIGEST, stamp, 0.5) == job_id
        with pytest.raises(ReplayConflict):
            await enqueue(conn, tenant, store, camera, DIGEST, stamp, 0.4)

    async def take():
        async with engine.begin() as conn:
            return await claim(conn)

    jobs = await asyncio.gather(take(), take())
    assert sum(job is not None for job in jobs) == 1
    job = next(job for job in jobs if job is not None)
    assert job.job_id == job_id
    event = Observation(
        event_id=uuid4(),
        camera_id=camera,
        visitor_id="temporary",
        event_type="ENTRY",
        observed_at=stamp,
        confidence=0.9,
    )
    # A worker crash before commit cannot publish either its events or success.
    with pytest.raises(RuntimeError, match="simulated crash"):
        async with engine.begin() as conn:
            await complete(conn, job, [event], 10)
            raise RuntimeError("simulated crash")
    async with engine.begin() as conn:
        assert (
            await conn.execute(select(func.count()).select_from(detection_events))
        ).scalar_one() == 0
        await complete(conn, job, [event], 10)
    async with engine.begin() as conn:
        with pytest.raises(LeaseLost):
            await complete(conn, job, [event], 10)
        state = (
            await conn.execute(select(video_jobs.c.status).where(video_jobs.c.job_id == job_id))
        ).scalar_one()
        assert state == "succeeded"
        assert (
            await conn.execute(
                select(func.count())
                .select_from(detection_events)
                .where(detection_events.c.tenant_id == tenant)
            )
        ).scalar_one() == 1


@pytest.mark.asyncio
async def test_expired_lease_is_fenced_and_retry_budget_is_bounded(queue_db):
    engine, tenant, store, camera = queue_db
    async with engine.begin() as conn:
        job_id = await enqueue(conn, tenant, store, camera, DIGEST, datetime.now(UTC), 0.5)
        first = await claim(conn)
        assert first is not None
    async with engine.begin() as conn:
        await conn.execute(
            update(video_jobs)
            .where(video_jobs.c.job_id == job_id)
            .values(lease_until=datetime.now(UTC) - timedelta(seconds=1))
        )
        second = await claim(conn)
        assert second is not None and second.attempts == 2
        with pytest.raises(LeaseLost):
            await complete(conn, first, [], 1)
        await fail(conn, second)
    async with engine.begin() as conn:
        third = await claim(conn)
        assert third is not None and third.attempts == 3
        await fail(conn, third)
        assert await claim(conn) is None
        assert (
            await conn.execute(select(video_jobs.c.status).where(video_jobs.c.job_id == job_id))
        ).scalar_one() == "failed"


@pytest.mark.asyncio
async def test_job_retains_selected_calibration(queue_db):
    engine, tenant, store, camera = queue_db
    calibration = uuid4()
    async with engine.begin() as conn:
        await conn.execute(
            insert(camera_calibrations).values(
                tenant_id=tenant,
                store_id=store,
                camera_id=camera,
                calibration_id=calibration,
                entry_line_y=0.4,
                inbound_direction="down",
            )
        )
        with pytest.raises(ValueError, match="does not belong"):
            await enqueue(
                conn, tenant, store, camera, DIGEST, datetime.now(UTC), calibration_id=uuid4()
            )
        await enqueue(
            conn, tenant, store, camera, DIGEST, datetime.now(UTC), calibration_id=calibration
        )
        job = await claim(conn)
        assert job is not None
        assert job.calibration_id == calibration
        assert job.entry_line_y == 0.4
        assert job.inbound_direction == "down"


@pytest.mark.asyncio
async def test_real_model_worker_publishes_success(queue_db, tmp_path):
    model = os.environ.get("VISION_MODEL_PATH")
    if not model:
        pytest.skip("requires pinned model")
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    engine, tenant, store, camera = queue_db
    clip = tmp_path / "empty.avi"
    writer = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"MJPG"), 5, (320, 240))
    assert writer.isOpened()
    try:
        for _ in range(3):
            writer.write(np.zeros((240, 320, 3), dtype=np.uint8))
    finally:
        writer.release()
    spool = tmp_path / "spool"
    digest = stage_clip(clip, spool)
    worker_url = os.environ.get("TEST_WORKER_POSTGRES_URL")
    if not worker_url:
        pytest.fail("restricted worker login required for real model integration")
    worker = postgres_engine(worker_url)
    try:
        async with worker.begin() as conn:
            await require_worker_role(conn)
            job_id = await enqueue(conn, tenant, store, camera, digest, datetime.now(UTC), 0.5)
            with pytest.raises(DBAPIError):
                async with conn.begin_nested():
                    await conn.execute(select(pos_transactions))
        assert await work_once(worker, spool, Path(model))
        assert not await work_once(worker, spool, Path(model))
    finally:
        await worker.dispose()
    async with engine.connect() as conn:
        with pytest.raises(RuntimeError, match="restricted"):
            await require_worker_role(conn)
        row = (
            (await conn.execute(select(video_jobs).where(video_jobs.c.job_id == job_id)))
            .mappings()
            .one()
        )
        assert row["status"] == "succeeded"
        assert row["frames_processed"] == 3
        assert row["events_emitted"] == 0
        assert row["duration_ms"] == 600


@pytest.mark.asyncio
async def test_restricted_worker_can_publish_events(queue_db):
    worker_url = os.environ.get("TEST_WORKER_POSTGRES_URL")
    if not worker_url:
        pytest.skip("requires a restricted worker integration login")
    _, tenant, store, camera = queue_db
    worker = postgres_engine(worker_url)
    try:
        stamp = datetime.now(UTC)
        async with worker.begin() as conn:
            await require_worker_role(conn)
            await enqueue(conn, tenant, store, camera, DIGEST, stamp, 0.5)
            job = await claim(conn)
            assert job is not None
        async with worker.begin() as conn:
            await complete(
                conn,
                job,
                [
                    Observation(
                        event_id=uuid4(),
                        camera_id=camera,
                        visitor_id="temporary",
                        event_type="ENTRY",
                        observed_at=stamp,
                        confidence=0.9,
                    )
                ],
                10,
            )
    finally:
        await worker.dispose()


@pytest.mark.asyncio
async def test_recorded_coverage_merges_successful_clips(queue_db):
    engine, tenant, store, camera = queue_db
    stamp = datetime(2026, 12, 10, tzinfo=UTC)
    async with engine.begin() as conn:
        for index, digest in enumerate(("b" * 64, "c" * 64)):
            await enqueue(
                conn, tenant, store, camera, digest, stamp + timedelta(seconds=index * 10), 0.5
            )
            job = await claim(conn)
            assert job is not None
            await complete(conn, job, [], 100, duration_ms=20_000)
        await enqueue(conn, tenant, store, camera, "d" * 64, stamp, 0.5)
        report = await recorded_coverage(conn, tenant, store, stamp, stamp + timedelta(minutes=1))
        assert not report.coverage_verified
        assert report.cameras[0].processed_span_seconds == 30
        assert report.cameras[0].successful_clips == 2
