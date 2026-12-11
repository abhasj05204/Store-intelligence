"""Database-backed job queue with fencing and atomic result publication."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from packages.contracts.src.contracts.business import Observation
from services.api.src.app.db.retail import InvalidCamera, ReplayConflict, ingest_observations
from services.api.src.app.db.schema import camera_calibrations, cameras, video_jobs

MAX_ATTEMPTS = 3
LEASE_DURATION = timedelta(minutes=30)


class LeaseLost(RuntimeError):
    pass


@dataclass(frozen=True)
class ClaimedJob:
    job_id: UUID
    tenant_id: UUID
    store_id: UUID
    camera_id: UUID
    clip_sha256: str
    clip_start: datetime
    entry_line_y: float
    lease_token: UUID
    attempts: int
    inbound_direction: str
    calibration_id: UUID | None


async def enqueue(
    conn: AsyncConnection,
    tenant_id: UUID,
    store_id: UUID,
    camera_id: UUID,
    clip_sha256: str,
    clip_start: datetime,
    entry_line_y: float | None = None,
    *,
    calibration_id: UUID | None = None,
) -> UUID:
    if (
        not re.fullmatch(r"[a-f0-9]{64}", clip_sha256)
        or clip_start.utcoffset() is None
        or (entry_line_y is None) == (calibration_id is None)
    ):
        raise ValueError("valid clip digest, timestamp and calibration required")
    available = await conn.execute(
        select(cameras.c.camera_id).where(
            cameras.c.tenant_id == tenant_id,
            cameras.c.store_id == store_id,
            cameras.c.camera_id == camera_id,
            cameras.c.enabled.is_(True),
        )
    )
    if available.scalar_one_or_none() is None:
        raise InvalidCamera("camera not available in this store")
    direction = "up"
    if calibration_id is not None:
        calibration = (
            await conn.execute(
                select(
                    camera_calibrations.c.entry_line_y, camera_calibrations.c.inbound_direction
                ).where(
                    camera_calibrations.c.tenant_id == tenant_id,
                    camera_calibrations.c.store_id == store_id,
                    camera_calibrations.c.camera_id == camera_id,
                    camera_calibrations.c.calibration_id == calibration_id,
                )
            )
        ).one_or_none()
        if calibration is None:
            raise ValueError("calibration does not belong to this camera")
        raw_line, raw_direction = calibration
        if not isinstance(raw_line, (float, int)) or not isinstance(raw_direction, str):
            raise TypeError("invalid stored camera calibration")
        entry_line_y, direction = float(raw_line), raw_direction
    if entry_line_y is None or not 0 < entry_line_y < 1:
        raise ValueError("invalid calibration line")
    job_id = uuid4()
    statement = (
        insert(video_jobs)
        .values(
            job_id=job_id,
            tenant_id=tenant_id,
            store_id=store_id,
            camera_id=camera_id,
            clip_sha256=clip_sha256,
            clip_start=clip_start,
            entry_line_y=entry_line_y,
            inbound_direction=direction,
            calibration_id=calibration_id,
            status="queued",
        )
        .on_conflict_do_nothing(constraint="uq_video_job_clip")
        .returning(video_jobs.c.job_id)
    )
    if (await conn.execute(statement)).scalar_one_or_none() is not None:
        return job_id
    row = (
        await conn.execute(
            select(
                video_jobs.c.job_id, video_jobs.c.entry_line_y, video_jobs.c.calibration_id
            ).where(
                video_jobs.c.tenant_id == tenant_id,
                video_jobs.c.store_id == store_id,
                video_jobs.c.camera_id == camera_id,
                video_jobs.c.clip_sha256 == clip_sha256,
                video_jobs.c.clip_start == clip_start,
            )
        )
    ).one()
    if row.entry_line_y != entry_line_y or row.calibration_id != calibration_id:
        raise ReplayConflict("clip already registered with different calibration")
    return row.job_id


async def claim(conn: AsyncConnection) -> ClaimedJob | None:
    expired = and_(
        video_jobs.c.status == "running",
        video_jobs.c.lease_until <= func.now(),
    )
    await conn.execute(
        update(video_jobs)
        .where(expired, video_jobs.c.attempts >= MAX_ATTEMPTS)
        .values(
            status="failed",
            lease_token=None,
            lease_until=None,
            finished_at=func.now(),
            error_code="attempts_exhausted",
        )
    )
    row = (
        (
            await conn.execute(
                select(video_jobs)
                .where(
                    or_(video_jobs.c.status == "queued", expired),
                    video_jobs.c.attempts < MAX_ATTEMPTS,
                )
                .order_by(video_jobs.c.created_at, video_jobs.c.job_id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        return None
    token = uuid4()
    attempts = row["attempts"] + 1
    await conn.execute(
        update(video_jobs)
        .where(video_jobs.c.job_id == row["job_id"])
        .values(
            status="running",
            attempts=attempts,
            lease_token=token,
            lease_until=func.now() + LEASE_DURATION,
            error_code=None,
        )
    )
    return ClaimedJob(
        row["job_id"],
        row["tenant_id"],
        row["store_id"],
        row["camera_id"],
        row["clip_sha256"],
        row["clip_start"],
        row["entry_line_y"],
        token,
        attempts,
        row["inbound_direction"],
        row["calibration_id"],
    )


async def renew(conn: AsyncConnection, job: ClaimedJob) -> None:
    result = await conn.execute(
        update(video_jobs)
        .where(
            video_jobs.c.job_id == job.job_id,
            video_jobs.c.status == "running",
            video_jobs.c.lease_token == job.lease_token,
            video_jobs.c.lease_until > func.now(),
        )
        .values(lease_until=func.now() + LEASE_DURATION)
        .returning(video_jobs.c.job_id)
    )
    if result.scalar_one_or_none() is None:
        raise LeaseLost("job lease no longer valid")


async def complete(
    conn: AsyncConnection,
    job: ClaimedJob,
    records: list[Observation],
    frames: int,
    *,
    duration_ms: int | None = None,
) -> None:
    if frames < 1 or any(record.camera_id != job.camera_id for record in records):
        raise ValueError("invalid video result")
    if duration_ms is not None and not 0 < duration_ms <= 300_000:
        raise ValueError("invalid recorded clip duration")
    # Renew takes the row lock until the transaction commits. The observations
    # and terminal state are therefore published together, or not at all.
    await renew(conn, job)
    for start in range(0, len(records), 500):
        await ingest_observations(conn, job.tenant_id, job.store_id, records[start : start + 500])
    await conn.execute(
        update(video_jobs)
        .where(video_jobs.c.job_id == job.job_id, video_jobs.c.lease_token == job.lease_token)
        .values(
            status="succeeded",
            lease_token=None,
            lease_until=None,
            finished_at=func.now(),
            frames_processed=frames,
            duration_ms=duration_ms,
            events_emitted=len(records),
            error_code=None,
        )
    )


async def fail(conn: AsyncConnection, job: ClaimedJob, *, permanent: bool = False) -> None:
    await renew(conn, job)
    terminal = permanent or job.attempts >= MAX_ATTEMPTS
    await conn.execute(
        update(video_jobs)
        .where(video_jobs.c.job_id == job.job_id, video_jobs.c.lease_token == job.lease_token)
        .values(
            status="failed" if terminal else "queued",
            lease_token=None,
            lease_until=None,
            finished_at=func.now() if terminal else None,
            error_code="processing_failed",
        )
    )
