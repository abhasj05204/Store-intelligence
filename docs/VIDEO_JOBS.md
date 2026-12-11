# Durable private-spool processing (development)

The worker is separate from the HTTP request lifecycle. PostgreSQL holds
the queue, attempt counter, renewable lease and status. Row locks and lease
tokens fence stale workers. Result observations and job success are written
in a single transaction. Identical clip content, camera and start time
deduplicate; changing calibration for the same registered clip is rejected.

Only trusted local operators may register authorized footage. Create a
private spool (owner-only permissions), compute SHA-256 of a clip, and
copy it to <digest>.clip inside that spool. Do not mount it into a public
web server. Files are limited to 64 MiB and checked against the digest
before processing. The existing five-minute constant-frame-rate evaluation
limit applies. Set POSTGRES_URL to a disposable migrated database.

```bash
uv run --locked --group vision python -m services.worker.video --spool data/clips register \
  --input /local/authorized.avi --tenant <tenant> --store <store> --camera <camera> \
  --clip-start 2026-12-10T09:00:00+05:30 --entry-line-y 0.5 --authorized
uv run --locked --group vision python -m services.worker.video --spool data/clips run \
  --model /local/object_detection_yolox_2022nov.onnx --once
```

Omit --once for a continuously running worker. The authenticated central
API exposes GET /api/v1/organizations/{tenant}/stores/{store}/video-jobs
(last 100 jobs). It never exposes file paths, hashes or raw video.

The local spool requires explicit operational cleanup and private access.
Do not register footage already imported manually or overlapping footage:
cross-run semantic deduplication and coverage reconciliation remain open.
This is not a public upload service, sandboxed decoder, production queue,
camera calibration UI or a commercial deployment. Worker permissions,
retention enforcement, quotas, resource isolation and real-world testing
remain mandatory before a customer pilot.
