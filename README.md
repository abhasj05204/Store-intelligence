# Store Intelligence AI

Incremental retail intelligence platform under development. The current
branch contains an authenticated PostgreSQL central API, local recorded-video
YOLOX inference candidate, replay-safe observation submission, POS imports,
observed sales/footfall metrics and a connected Next.js development console.
It is not a production or pilot-ready SaaS release.

## Local development (Python 3.12)

Install uv 0.10.0, then run from the repository root:

```bash
uv sync --locked
uv run --locked python -m pytest -q
uv run --locked ruff check services packages tests
uv run --locked ruff format --check services packages tests
uv run --locked mypy services packages
```

For the central API, use an explicitly configured disposable PostgreSQL
database, run Alembic migrations, and configure an approved OIDC access-token
issuer. Use the [restricted API database role](docs/DATABASE_SECURITY.md).
See [central API guide](docs/CENTRAL_API.md) for owner bootstrap and startup. Never point tests at customer data.

For local video inference, install the optional vision dependencies and
obtain the pinned model from the official source described in the
[vision baseline](docs/VISION_BASELINE.md). No model weights or raw footage
are stored in Git. Process only authorized clips. A generated blank clip
is used to smoke-test the model and [durable local video worker](docs/VIDEO_JOBS.md),
not the retail accuracy requirement. Configure a [camera calibration](docs/CALIBRATION.md)
before evaluating authorized footage.

For the web console, see [apps/web](apps/web/README.md). The console
uses an externally issued token held in memory; no production login or
commercial deployment is provided.

## Legacy prototype

```bash
uv run --locked uvicorn services.api.src.app.main:app --host 127.0.0.1 --port 8000
# Explicit synthetic-only smoke against a disposable loopback API:
uv run --locked python -m services.edge.src.pipeline.smoke --simulate
```

The legacy SQLite API is separate, unauthenticated and local-only. Its
synthetic data is not AI inference and must never be treated as customer
analytics. See [foundation audit](docs/FOUNDATION_AUDIT.md) and
[measurement limits](docs/MEASUREMENT_LIMITS.md).

## Release limits

API store assignments, tenant RLS, versioned horizontal calibration and a
private local job queue are implemented. The worker uses a distinct restricted database role; recorded clip span
diagnostics and an offline counting evaluator are available. See
[database security](docs/DATABASE_SECURITY.md),
[recorded coverage](docs/RECORDED_COVERAGE.md), and
[counting evaluation](docs/COUNTING_EVALUATION.md).
Real provider integration, production upload/retention, actual camera
accuracy and coverage, staff exclusion, web sign-in and browser E2E
validation remain open. No pricing, customer pilot, real data,
commercial license approval or production deployment is claimed.
