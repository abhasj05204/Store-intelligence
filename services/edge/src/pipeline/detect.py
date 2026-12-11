"""Local, explicitly authorized recorded-video inference; no raw video upload."""

from __future__ import annotations

import argparse
import os
from datetime import datetime, timedelta
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

from packages.contracts.src.contracts.business import Observation
from packages.vision.src.vision.bytetrack_adapter import ByteTrackAssociation
from packages.vision.src.vision.detector import PersonDetector
from packages.vision.src.vision.tracker import Tracker


def process_video(
    video: Path,
    model: Path,
    camera_id: UUID,
    output: Path,
    clip_start: datetime,
    entry_line_y: float,
    *,
    authorized: bool,
    inbound_direction: str = "up",
) -> dict[str, int]:
    if not authorized:
        raise PermissionError("explicit permission to process this footage is required")
    if not video.is_file():
        raise FileNotFoundError("local video file not found")
    if clip_start.utcoffset() is None:
        raise ValueError("clip start must include a timezone offset")
    if output.exists():
        raise FileExistsError("output exists; replay the existing events instead of regenerating")

    import cv2

    tracker = Tracker(zones={}, entry_line_y=entry_line_y, inbound_direction=inbound_direction)
    detector = PersonDetector(model, threshold=0.1)
    capture = cv2.VideoCapture(str(video))
    temp_path: Path | None = None
    frames = events = 0
    try:
        if not capture.isOpened():
            raise ValueError("cannot decode local video")
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        if not isfinite(fps) or not 0 < fps <= 240:
            raise ValueError("unsupported frame rate")
        association = ByteTrackAssociation(fps)
        declared_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        max_frames = int(300 * fps)
        if declared_frames > max_frames:
            raise ValueError("local evaluation clips are limited to five minutes")
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output.parent, delete=False
        ) as stream:
            temp_path = Path(stream.name)
            while True:
                available, frame = capture.read()
                if not available:
                    break
                if frames >= max_frames:
                    raise ValueError("clip exceeded five-minute processing limit")
                offset = frames / fps
                observations = association.update(detector.detect(frame))
                tracker.retain_tracks(set(observations))
                for track_id, detection in observations.items():
                    for row in tracker.update(
                        track_id,
                        detection.bbox,
                        detection.confidence,
                        frame.shape[1],
                        frame.shape[0],
                        offset * 1000,
                        False,
                    ):
                        event = Observation.model_validate(
                            {
                                "event_id": uuid4(),
                                "camera_id": camera_id,
                                "visitor_id": row["visitor_id"],
                                "event_type": row["event_type"],
                                "observed_at": clip_start + timedelta(seconds=offset),
                                "zone_id": row["zone_id"],
                                "dwell_ms": row["dwell_ms"],
                                "confidence": row["confidence"],
                                "is_staff": False,
                            }
                        )
                        stream.write(event.model_dump_json() + "\n")
                        events += 1
                frames += 1
            if not frames:
                raise ValueError("no video frames decoded")
            if declared_frames > 0 and frames < declared_frames:
                raise ValueError("video decode ended before the declared frame count")
            stream.flush()
            os.fsync(stream.fileno())
        # Publish only a completed local result and do not overwrite a prior run.
        os.link(temp_path, output)
        return {
            "frames_processed": frames,
            "events": events,
            "duration_ms": max(1, round(frames * 1000 / fps)),
        }
    finally:
        capture.release()
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--camera", type=UUID, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--clip-start", type=datetime.fromisoformat, required=True)
    parser.add_argument("--entry-line-y", type=float, required=True)
    parser.add_argument("--authorized", action="store_true", required=True)
    parser.add_argument("--inbound-direction", choices=["up", "down"], default="up")
    args = parser.parse_args()
    result = process_video(
        args.input,
        args.model,
        args.camera,
        args.output,
        args.clip_start,
        args.entry_line_y,
        authorized=args.authorized,
        inbound_direction=args.inbound_direction,
    )
    print(result)


if __name__ == "__main__":
    main()
