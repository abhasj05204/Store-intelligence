"""Private local-spool worker. No public raw-video upload is enabled."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from packages.contracts.src.contracts.business import Observation
from services.api.src.app.db.engine import postgres_engine
from services.api.src.app.db.video_jobs import (
    ClaimedJob,
    LeaseLost,
    claim,
    complete,
    enqueue,
    fail,
    renew,
)
from services.api.src.app.security.db_scope import require_worker_role
from services.edge.src.pipeline.detect import process_video
from services.edge.src.pipeline.submit import load_observations

MAX_CLIP_BYTES = 64 * 1024 * 1024
logger = logging.getLogger(__name__)


def private_spool(spool: Path) -> Path:
    spool.mkdir(mode=0o700, parents=True, exist_ok=True)
    root = spool.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("spool must be a directory")
    if os.name == "posix" and root.stat().st_mode & 0o077:
        raise PermissionError("spool must not grant group or other access")
    return root


def verified_clip(spool: Path, digest: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("invalid clip digest")
    root = private_spool(spool)
    path = root / (digest + ".clip")
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= MAX_CLIP_BYTES:
        raise ValueError("expected private spool clip, maximum 64 MiB")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("clip digest mismatch")
    return path


def stage_clip(source: Path, spool: Path) -> str:
    root = private_spool(spool)
    if not source.is_file() or not 0 < source.stat().st_size <= MAX_CLIP_BYTES:
        raise ValueError("expected nonempty local clip, maximum 64 MiB")
    digest = hashlib.sha256()
    size = 0
    temporary: Path | None = None
    try:
        with (
            source.open("rb") as input_stream,
            NamedTemporaryFile(dir=root, delete=False) as output_stream,
        ):
            temporary = Path(output_stream.name)
            while chunk := input_stream.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_CLIP_BYTES:
                    raise ValueError("clip exceeds 64 MiB")
                digest.update(chunk)
                output_stream.write(chunk)
            if not size:
                raise ValueError("clip is empty")
            output_stream.flush()
            os.fsync(output_stream.fileno())
        checksum = digest.hexdigest()
        try:
            os.link(temporary, root / (checksum + ".clip"))
        except FileExistsError:
            verified_clip(root, checksum)
        return checksum
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


async def register(args: argparse.Namespace) -> None:
    if not args.authorized:
        raise PermissionError("authorized footage required")
    digest = stage_clip(args.input, args.spool)
    engine = postgres_engine(os.environ["WORKER_POSTGRES_URL"])
    try:
        async with engine.begin() as conn:
            await require_worker_role(conn)
            job_id = await enqueue(
                conn,
                args.tenant,
                args.store,
                args.camera,
                digest,
                args.clip_start,
                args.entry_line_y,
                calibration_id=args.calibration,
            )
        print(job_id)
    finally:
        await engine.dispose()


def infer(job: ClaimedJob, spool: Path, model: Path) -> tuple[list[Observation], int, int]:
    import cv2

    clip = verified_clip(spool, job.clip_sha256)
    with TemporaryDirectory(prefix="retail-job-") as directory:
        output = Path(directory) / "observations.jsonl"
        try:
            result = process_video(
                clip,
                model,
                job.camera_id,
                output,
                job.clip_start,
                job.entry_line_y,
                authorized=True,
                inbound_direction=job.inbound_direction,
            )
        except cv2.error as exc:
            raise ValueError("video decoder or inference failed") from exc
        return load_observations(output), result["frames_processed"], result["duration_ms"]


async def heartbeat(engine: AsyncEngine, job: ClaimedJob, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except TimeoutError:
            async with engine.begin() as conn:
                await renew(conn, job)


async def work_once(engine: AsyncEngine, spool: Path, model: Path) -> bool:
    async with engine.begin() as conn:
        job = await claim(conn)
    if job is None:
        return False
    stop = asyncio.Event()
    pulse = asyncio.create_task(heartbeat(engine, job, stop))
    try:
        try:
            records, frames, duration_ms = await asyncio.to_thread(infer, job, spool, model)
        finally:
            stop.set()
            await pulse
        async with engine.begin() as conn:
            await complete(conn, job, records, frames, duration_ms=duration_ms)
        logger.info("video job succeeded: %s", job.job_id)
    except LeaseLost:
        logger.warning("video job lease lost: %s", job.job_id)
    except (ValueError, OSError, RuntimeError, SQLAlchemyError, ImportError):
        logger.warning("video job processing failed: %s", job.job_id)
        try:
            async with engine.begin() as conn:
                await fail(conn, job)
        except LeaseLost:
            logger.warning("cannot update expired job: %s", job.job_id)
    return True


async def work(args: argparse.Namespace) -> None:
    engine = postgres_engine(os.environ["WORKER_POSTGRES_URL"])
    try:
        async with engine.connect() as conn:
            await require_worker_role(conn)
        while True:
            processed = await work_once(engine, args.spool, args.model)
            if args.once:
                return
            if not processed:
                await asyncio.sleep(2)
    finally:
        await engine.dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--spool", type=Path, default=Path(os.environ.get("VIDEO_SPOOL", "data/clips"))
    )
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("register")
    add.add_argument("--input", type=Path, required=True)
    add.add_argument("--tenant", type=UUID, required=True)
    add.add_argument("--store", type=UUID, required=True)
    add.add_argument("--camera", type=UUID, required=True)
    add.add_argument("--clip-start", type=datetime.fromisoformat, required=True)
    calibration = add.add_mutually_exclusive_group(required=True)
    calibration.add_argument("--entry-line-y", type=float)
    calibration.add_argument("--calibration", type=UUID)
    add.add_argument("--authorized", action="store_true", required=True)
    run = commands.add_parser("run")
    run.add_argument("--model", type=Path, required=True)
    run.add_argument("--once", action="store_true")
    args = parser.parse_args()
    asyncio.run(register(args) if args.command == "register" else work(args))


if __name__ == "__main__":
    main()
