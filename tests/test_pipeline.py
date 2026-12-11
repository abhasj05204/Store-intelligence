from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

from packages.vision.src.vision.emit import emit_batch, emit_event
from packages.vision.src.vision.tracker import Tracker

# ── Helpers ───────────────────────────────────────────────────────────────────

STORE = "STORE_BLR_002"
CAM   = "CAM_ENTRY_01"


def _base_event(**overrides) -> dict:
    event = {
        "event_id": str(uuid.uuid4()),
        "store_id": STORE,
        "camera_id": CAM,
        "visitor_id": f"VIS_{uuid.uuid4().hex[:6]}",
        "event_type": "ENTRY",
        "timestamp": "2026-03-03T14:22:10Z",
        "zone_id": None,
        "dwell_ms": 0,
        "is_staff": False,
        "confidence": 0.91,
        "metadata": {"queue_depth": None, "sku_zone": None, "session_seq": 1},
    }
    event.update(overrides)
    return event


def _make_tracker(entry_line_y: float = 0.55) -> Tracker:
    return Tracker(entry_line_y=entry_line_y)


def _bbox_at(cx_frac: float, cy_frac: float, fw: int = 1920, fh: int = 1080):
    """Return a pixel bbox centred at (cx_frac, cy_frac)."""
    cx, cy = cx_frac * fw, cy_frac * fh
    return (cx - 30, cy - 60, cx + 30, cy + 60)


# ── emit_event tests ──────────────────────────────────────────────────────────

class TestEmitEvent:
    def test_valid_event_written(self, tmp_path):
        out = str(tmp_path / "events.jsonl")
        result = emit_event(_base_event(), out)
        assert result is True
        lines = Path(out).read_text().strip().split("\n")
        assert len(lines) == 1
        parsed = json.loads(lines[0])
        assert parsed["event_type"] == "ENTRY"

    def test_invalid_event_rejected(self, tmp_path):
        out = str(tmp_path / "events.jsonl")
        bad = _base_event()
        bad["confidence"] = 2.5          # violates ge=0 le=1
        result = emit_event(bad, out)
        assert result is False
        assert not Path(out).exists()

    def test_missing_required_field_rejected(self, tmp_path):
        out = str(tmp_path / "events.jsonl")
        bad = _base_event()
        del bad["store_id"]
        result = emit_event(bad, out)
        assert result is False

    def test_multiple_events_appended(self, tmp_path):
        out = str(tmp_path / "events.jsonl")
        emit_event(_base_event(), out)
        emit_event(_base_event(event_type="EXIT"), out)
        lines = Path(out).read_text().strip().split("\n")
        assert len(lines) == 2

    def test_emit_batch_partial_failure(self, tmp_path):
        out = str(tmp_path / "events.jsonl")
        good = _base_event()
        bad  = _base_event()
        bad["confidence"] = -1.0
        result = emit_batch([good, bad], out)
        assert result["accepted"] == 1
        assert len(result["errors"]) == 1


# Tracker observations are fixture rows, not real inference.


def observe(tracker, track_id, x, y, ms, staff=False):
    return tracker.update(track_id, _bbox_at(x, y), 0.9, 1920, 1080, ms, staff)


def test_first_sighting_is_not_entry():
    tracker = _make_tracker()
    assert observe(tracker, 1, 0.25, 0.2, 0) == []
    assert observe(tracker, 2, 0.25, 0.8, 0) == []


def test_confirmed_crossing_and_exit():
    tracker = _make_tracker()
    observe(tracker, 1, 0.25, 0.8, 0)
    inside = observe(tracker, 1, 0.25, 0.2, 1000)
    entry = next(e for e in inside if e["event_type"] == "ENTRY")
    outside = observe(tracker, 1, 0.25, 0.8, 3000)
    exit_event = next(e for e in outside if e["event_type"] == "EXIT")
    assert entry["visitor_id"] == exit_event["visitor_id"]
    assert observe(tracker, 1, 0.25, 0.8, 4000) == []


def test_group_entries_with_similar_boxes_remain_distinct():
    tracker = _make_tracker()
    entries = []
    for track_id in range(3):
        observe(tracker, track_id, 0.25, 0.8, 0)
        events = observe(tracker, track_id, 0.25, 0.2, 1000)
        entries.extend(e for e in events if e["event_type"] == "ENTRY")
    assert len(entries) == 3
    assert len({e["visitor_id"] for e in entries}) == 3


def test_same_track_reentry_is_a_new_visit():
    tracker = _make_tracker()
    observe(tracker, 1, 0.25, 0.8, 0)
    first = observe(tracker, 1, 0.25, 0.2, 1000)[0]
    observe(tracker, 1, 0.25, 0.8, 2000)
    second = observe(tracker, 1, 0.25, 0.2, 3000)[0]
    assert first["event_type"] == second["event_type"] == "ENTRY"
    assert first["visitor_id"] != second["visitor_id"]


def test_dwell_uses_observed_zone_start():
    tracker = _make_tracker()
    observe(tracker, 1, 0.25, 0.8, 0)
    events = observe(tracker, 1, 0.25, 0.2, 1000)
    assert any(e["event_type"] == "ZONE_ENTER" for e in events)
    assert not observe(tracker, 1, 0.25, 0.2, 30000)
    events = observe(tracker, 1, 0.25, 0.2, 31000)
    assert next(e for e in events if e["event_type"] == "ZONE_DWELL")["dwell_ms"] == 30000
    events = observe(tracker, 1, 0.75, 0.2, 35000)
    assert next(e for e in events if e["event_type"] == "ZONE_EXIT")["dwell_ms"] == 34000


def test_end_of_clip_does_not_invent_exit():
    tracker = _make_tracker()
    observe(tracker, 1, 0.25, 0.8, 0)
    observe(tracker, 1, 0.25, 0.2, 1000)
    assert tracker.flush_exits(60000) == []
    assert observe(tracker, 1, 0.25, 0.2, 0) == []


def test_staff_flag_propagates():
    tracker = _make_tracker()
    observe(tracker, 1, 0.25, 0.8, 0, staff=True)
    events = observe(tracker, 1, 0.25, 0.2, 1000, staff=True)
    assert events and all(e["is_staff"] for e in events)


def test_out_of_order_observation_rejected():
    tracker = _make_tracker()
    observe(tracker, 1, 0.25, 0.8, 1000)
    with pytest.raises(ValueError, match="ordered"):
        observe(tracker, 1, 0.25, 0.2, 0)
