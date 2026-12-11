"""Check both configured line directions without a detector."""

from packages.vision.src.vision.tracker import Tracker


def test_downward_inbound_and_upward_exit():
    tracker = Tracker(zones={}, entry_line_y=0.5, inbound_direction="down")
    assert tracker.update(1, (10, 10, 20, 20), 0.9, 100, 100, 0, False) == []
    entered = tracker.update(1, (10, 70, 20, 80), 0.9, 100, 100, 1000, False)
    assert [row["event_type"] for row in entered] == ["ENTRY"]
    exited = tracker.update(1, (10, 10, 20, 20), 0.9, 100, 100, 2000, False)
    assert [row["event_type"] for row in exited] == ["EXIT"]
