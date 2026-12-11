"""Consecutive association tests; optional actual model smoke on generated video."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from packages.vision.src.vision.association import ConsecutiveAssociation
from packages.vision.src.vision.detector import Detection
from services.edge.src.pipeline.detect import process_video


def test_association_ends_identity_after_missing_frame():
    tracker = ConsecutiveAssociation()
    first = tracker.update([Detection((0, 0, 20, 20), 0.9)])
    second = tracker.update([Detection((2, 2, 22, 22), 0.9)])
    assert list(first) == list(second)
    assert tracker.update([]) == {}
    third = tracker.update([Detection((2, 2, 22, 22), 0.9)])
    assert list(third) != list(first)


def test_pinned_model_on_generated_clip(tmp_path):
    model = os.environ.get("VISION_MODEL_PATH")
    if not model:
        pytest.skip("actual model smoke requires the pinned checkpoint")
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    video = tmp_path / "empty.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 5, (320, 240))
    assert writer.isOpened()
    try:
        for _ in range(3):
            writer.write(np.zeros((240, 320, 3), dtype=np.uint8))
    finally:
        writer.release()
    result = process_video(
        video,
        Path(model),
        uuid4(),
        tmp_path / "observations.jsonl",
        datetime.now(UTC),
        0.5,
        authorized=True,
    )
    assert result == {"frames_processed": 3, "events": 0, "duration_ms": 600}
    assert (tmp_path / "observations.jsonl").read_text() == ""
