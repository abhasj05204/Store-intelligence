"""Validate replay-file integrity and endpoint safety."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from packages.contracts.src.contracts.business import Observation
from services.edge.src.pipeline.submit import endpoint, event_batches, load_observations


def test_replay_preserves_event_ids_and_batches(tmp_path):
    records = [
        Observation(
            event_id=uuid4(),
            camera_id=uuid4(),
            visitor_id="temporary",
            event_type="ENTRY",
            observed_at=datetime.now(UTC),
            confidence=0.9,
        )
        for _ in range(501)
    ]
    path = tmp_path / "events.jsonl"
    path.write_text("\n".join(record.model_dump_json() for record in records))
    loaded = load_observations(path)
    assert [r.event_id for r in loaded] == [r.event_id for r in records]
    assert [len(batch) for batch in event_batches(loaded)] == [500, 1]
    path.write_text(records[0].model_dump_json() + "\n" + records[0].model_dump_json())
    with pytest.raises(ValueError, match="duplicate"):
        load_observations(path)


def test_api_origin_validation():
    tenant, store = uuid4(), uuid4()
    assert endpoint("https://retail.example", tenant, store).endswith("/events")
    assert endpoint("http://127.0.0.1:8001", tenant, store).endswith("/events")
    for origin in (
        "http://retail.example",
        "https://user:pass@retail.example",
        "https://retail.example/path",
        "https://retail.example?token=secret",
    ):
        with pytest.raises(ValueError):
            endpoint(origin, tenant, store)
