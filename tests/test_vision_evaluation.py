"""Measure errors per window rather than cancelling over- and undercounts."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from packages.contracts.src.contracts.business import Observation
from packages.vision.src.vision.evaluate import TruthWindow, evaluate

START = datetime(2026, 12, 10, tzinfo=UTC)


def window(camera, offset, entries=0, exits=0):
    return TruthWindow(
        camera_id=camera,
        start=START + timedelta(minutes=offset),
        end=START + timedelta(minutes=offset + 1),
        entries=entries,
        exits=exits,
    )


def event(camera, offset, kind="ENTRY", staff=False):
    return Observation(
        event_id=uuid4(),
        camera_id=camera,
        visitor_id="temporary",
        event_type=kind,
        observed_at=START + timedelta(seconds=offset),
        is_staff=staff,
        confidence=0.9,
    )


def test_window_errors_do_not_cancel():
    camera = uuid4()
    report = evaluate(
        [window(camera, 0, entries=2), window(camera, 1, entries=0)],
        [event(camera, 20), event(camera, 80)],
    )
    assert report.entries.truth == report.entries.observed == 2
    assert report.entries.absolute_error == 2
    assert report.entries.wape == 1
    assert report.entries.zero_truth_false_positives == 1
    assert report.exits.wape is None
    assert not report.within_wape_target
    assert not report.release_validated


def test_half_open_boundaries_and_staff():
    camera = uuid4()
    report = evaluate(
        [window(camera, 0, entries=1), window(camera, 1, exits=1)],
        [event(camera, 0), event(camera, 60, "EXIT"), event(camera, 20, staff=True)],
    )
    assert report.entries.wape == report.exits.wape == 0
    assert report.within_wape_target
    assert not report.release_validated


def test_missing_annotations_and_duplicate_observations():
    camera = uuid4()
    crossing = event(camera, 60)
    report = evaluate([window(camera, 0)], [crossing, event(uuid4(), 0)])
    assert report.outside_window_crossings == 2
    assert not report.within_wape_target
    with pytest.raises(ValueError, match="overlap"):
        evaluate([window(camera, 0), window(camera, 0)], [])
    with pytest.raises(ValueError, match="duplicate"):
        evaluate([window(camera, 0)], [crossing, crossing])
