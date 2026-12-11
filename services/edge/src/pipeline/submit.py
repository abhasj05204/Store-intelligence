"""Submit a completed local observation file without regenerating event IDs."""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

from packages.contracts.src.contracts.business import ImportResult, Observation

MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_EVENTS = 20_000
BATCH_SIZE = 500


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def load_observations(path: Path) -> list[Observation]:
    if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("expected an observation file of at most 16 MiB")
    records: list[Observation] = []
    ids: set[UUID] = set()
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if len(records) >= MAX_EVENTS:
                raise ValueError("observation file exceeds 20000 events")
            if not line.strip():
                continue
            record = Observation.model_validate_json(line)
            if record.event_id in ids:
                raise ValueError("duplicate event ID in observation file")
            ids.add(record.event_id)
            records.append(record)
    return records


def event_batches(records: list[Observation]) -> Iterator[list[Observation]]:
    for start in range(0, len(records), BATCH_SIZE):
        yield records[start : start + BATCH_SIZE]


def endpoint(base: str, tenant: UUID, store: UUID) -> str:
    parsed = urlsplit(base)
    local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (
        not parsed.hostname
        or (parsed.scheme != "https" and not (local and parsed.scheme == "http"))
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise ValueError("use an HTTPS API origin, or an HTTP loopback origin for development")
    return f"{base.rstrip('/')}/api/v1/organizations/{tenant}/stores/{store}/events"


def submit(path: Path, origin: str, tenant: UUID, store: UUID, token: str) -> ImportResult:
    if not token or len(token) > 16384 or "\n" in token or "\r" in token:
        raise ValueError("valid API access token required")
    target = endpoint(origin, tenant, store)
    records = load_observations(path)
    opener = build_opener(NoRedirect())
    accepted = duplicates = 0
    for batch in event_batches(records):
        payload = json.dumps(
            {"events": [record.model_dump(mode="json") for record in batch]}
        ).encode()
        request = Request(
            target,
            data=payload,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(request, timeout=30) as response:
            result = ImportResult.model_validate_json(response.read(65536))
        if (
            result.accepted < 0
            or result.duplicates < 0
            or result.accepted + result.duplicates != len(batch)
        ):
            raise RuntimeError("central API did not acknowledge the entire batch")
        accepted += result.accepted
        duplicates += result.duplicates
    return ImportResult(accepted=accepted, duplicates=duplicates)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--tenant", type=UUID, required=True)
    parser.add_argument("--store", type=UUID, required=True)
    args = parser.parse_args()
    result = submit(
        args.file, args.origin, args.tenant, args.store, os.environ["CENTRAL_API_TOKEN"]
    )
    print(result.model_dump_json())


if __name__ == "__main__":
    main()
