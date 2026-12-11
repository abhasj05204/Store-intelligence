# Store Intelligence AI

Experimental retail analytics backend. This repository currently contains a
FastAPI/SQLite prototype with event ingestion, store metrics, funnel, zone
aggregates, anomaly rules and a health endpoint. It is not a deployed SaaS
product. Real Computer Vision, authentication and tenant isolation are not yet
implemented; existing metric logic is under review.

## Local development

Use Python 3.12 (3.11 is used by the current Dockerfile).
Run from the repository root:

```bash
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/docs for the OpenAPI interface. This is API
documentation, not a retail dashboard.

Alternatively, run `docker compose up --build` for local development.
The Compose port is bound to loopback. Do not expose this unauthenticated API
to the public internet.

## Synthetic smoke test

With the local API running:

```bash
python -m pipeline.smoke --simulate
# Bash wrapper:
bash pipeline/run.sh --simulate
```

This inserts synthetic entries for DEMO_SYNTHETIC only. It never processes
video, and cannot be used to establish model accuracy. The real-video CLI
fails explicitly until D10 implements inference. Use only a disposable local
database for synthetic testing.

## Development status

See [foundation audit](docs/FOUNDATION_AUDIT.md) for known issues and the
preserved baseline. D02 runtime changes are pending runtime verification;
D03 corrects business rules, D04 repairs and verifies tests/CI, and D05
introduces the monorepo and reproducible dependency lock.
No customer data should be used until privacy, security and licensing
requirements have been satisfied.
