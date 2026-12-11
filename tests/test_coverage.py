"""Overlapping video clips must not inflate processed time."""

from datetime import UTC, datetime, timedelta

from services.api.src.app.db.coverage import union_seconds

START = datetime(2026, 12, 10, tzinfo=UTC)


def test_merge_overlap_and_clip_to_window():
    end = START + timedelta(seconds=60)
    spans = [
        (START - timedelta(seconds=10), START + timedelta(seconds=20)),
        (START + timedelta(seconds=10), START + timedelta(seconds=30)),
        (START + timedelta(seconds=50), START + timedelta(seconds=80)),
    ]
    assert union_seconds(spans, START, end) == 40
    assert union_seconds([], START, end) == 0


def test_touching_and_nested_intervals():
    end = START + timedelta(seconds=60)
    spans = [
        (START, START + timedelta(seconds=20)),
        (START + timedelta(seconds=5), START + timedelta(seconds=10)),
        (START + timedelta(seconds=20), START + timedelta(seconds=30)),
    ]
    assert union_seconds(spans, START, end) == 30
