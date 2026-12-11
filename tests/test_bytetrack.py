"""Exercise the actual optional ByteTrack implementation on fixture detections."""

import pytest

from packages.vision.src.vision.bytetrack_adapter import ByteTrackAssociation
from packages.vision.src.vision.detector import Detection


def test_bytetrack_observed_track_and_empty_frame():
    pytest.importorskip("trackers")
    tracker = ByteTrackAssociation(30)
    active = {}
    for step in range(5):
        active = tracker.update([Detection((20 + step, 20, 70 + step, 100), 0.95)])
    assert len(active) == 1
    assert tracker.update([]) == {}
