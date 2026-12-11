"""Guard the distinction between synthetic smoke data and real inference."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from packages.contracts.src.contracts.models import StoreEvent
from services.edge.src.pipeline.detect import process_video
from services.edge.src.pipeline.smoke import make_events


def test_synthetic_events_validate_and_are_namespaced():
    events = make_events()
    assert len(events) == 20
    assert len({event["event_id"] for event in events}) == 20
    for event in events:
        parsed = StoreEvent.model_validate(event)
        assert parsed.store_id == "DEMO_SYNTHETIC"
        assert parsed.visitor_id.startswith("DEMO_")
        assert parsed.timestamp <= datetime.now(UTC)


def test_real_inference_requires_explicit_permission(tmp_path):
    output = tmp_path / "events.jsonl"
    with pytest.raises(PermissionError):
        process_video(
            tmp_path / "missing.mp4",
            tmp_path / "model.onnx",
            uuid4(),
            output,
            datetime.now(UTC),
            0.5,
            authorized=False,
        )
    assert not output.exists()
