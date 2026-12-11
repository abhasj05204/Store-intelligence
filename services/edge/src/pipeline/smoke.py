"""Explicit synthetic smoke test for a local development API."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4


def make_events(count: int = 20) -> list[dict]:
    now = datetime.now(UTC)
    return [
        {
            "event_id": str(uuid4()),
            "store_id": "DEMO_SYNTHETIC",
            "camera_id": "DEMO_ENTRY",
            "visitor_id": f"DEMO_{uuid4().hex}",
            "event_type": "ENTRY",
            "timestamp": (now - timedelta(seconds=count - i)).isoformat(),
            "zone_id": None,
            "dwell_ms": 0,
            "is_staff": False,
            "confidence": 1.0,
            "metadata": {"queue_depth": None, "sku_zone": None, "session_seq": 1},
        }
        for i in range(count)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--simulate",
        action="store_true",
        required=True,
        help="Explicitly opt into synthetic test data",
    )
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    url = urlsplit(args.api_url)
    if (
        url.scheme != "http"
        or url.hostname not in {"localhost", "127.0.0.1", "::1"}
        or url.username
        or url.password
        or url.path not in {"", "/"}
        or url.query
        or url.fragment
    ):
        parser.error("Synthetic smoke tests are restricted to a local HTTP API.")
    events = make_events()
    request = Request(
        args.api_url.rstrip("/") + "/events/ingest",
        data=json.dumps(events).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("accepted") != len(events) or result.get("errors"):
        raise SystemExit(f"Synthetic smoke test failed: {result}")
    print(f"SYNTHETIC ONLY: accepted {len(events)} demo entries; no video was processed.")


if __name__ == "__main__":
    main()
