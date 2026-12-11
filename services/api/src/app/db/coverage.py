"""Report processed recorded clip spans, not live uptime or verified accuracy."""

from datetime import datetime, timedelta
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncConnection

from services.api.src.app.db.retail import require_store
from services.api.src.app.db.schema import cameras, video_jobs


class CameraCoverage(BaseModel):
    camera_id: UUID
    enabled: bool
    processed_span_seconds: float
    successful_clips: int
    unknown_duration_clips: int


class RecordedCoverage(BaseModel):
    start: datetime
    end: datetime
    cameras: list[CameraCoverage]
    coverage_verified: bool = False


def union_seconds(
    spans: list[tuple[datetime, datetime]], start: datetime, end: datetime
) -> float:
    """Clip half-open intervals to the window and merge overlaps."""
    clipped = sorted(
        (max(a, start), min(b, end)) for a, b in spans if a < b and a < end and b > start
    )
    total = timedelta()
    current_start: datetime | None = None
    current_end: datetime | None = None
    for a, b in clipped:
        if current_end is None or current_start is None:
            current_start, current_end = a, b
        elif a > current_end:
            total += current_end - current_start
            current_start, current_end = a, b
        else:
            current_end = max(current_end, b)
    if current_start is not None and current_end is not None:
        total += current_end - current_start
    return total.total_seconds()


async def recorded_coverage(
    conn: AsyncConnection, tenant_id: UUID, store_id: UUID, start: datetime, end: datetime
) -> RecordedCoverage:
    if end <= start or end - start > timedelta(days=31):
        raise ValueError("use a positive window of at most 31 days")
    await require_store(conn, tenant_id, store_id)
    camera_rows = (
        await conn.execute(
            select(cameras.c.camera_id, cameras.c.enabled)
            .where(cameras.c.tenant_id == tenant_id, cameras.c.store_id == store_id)
            .order_by(cameras.c.camera_id)
        )
    ).all()
    # Clips are bounded to five minutes; read possible overlaps, including
    # clips starting before the requested interval.
    jobs = (
        await conn.execute(
            select(video_jobs.c.camera_id, video_jobs.c.clip_start, video_jobs.c.duration_ms)
            .where(
                video_jobs.c.tenant_id == tenant_id,
                video_jobs.c.store_id == store_id,
                video_jobs.c.status == "succeeded",
                video_jobs.c.clip_start >= start - timedelta(minutes=5),
                video_jobs.c.clip_start < end,
            )
        )
    ).all()
    spans: dict[UUID, list[tuple[datetime, datetime]]] = {}
    unknown: dict[UUID, int] = {}
    for job in jobs:
        camera = job.camera_id
        if job.duration_ms is None:
            if job.clip_start >= start:
                unknown[camera] = unknown.get(camera, 0) + 1
            continue
        finish = job.clip_start + timedelta(milliseconds=job.duration_ms)
        if finish > start:
            spans.setdefault(camera, []).append((job.clip_start, finish))
    return RecordedCoverage(
        start=start,
        end=end,
        cameras=[
            CameraCoverage(
                camera_id=row.camera_id,
                enabled=row.enabled,
                processed_span_seconds=union_seconds(spans.get(row.camera_id, []), start, end),
                successful_clips=len(spans.get(row.camera_id, [])) + unknown.get(row.camera_id, 0),
                unknown_duration_clips=unknown.get(row.camera_id, 0),
            )
            for row in camera_rows
        ],
    )
