# ADR 0002 — Incremental monorepo migration

Use normal Python package paths within a single repository, with the project
root as the execution directory. Do not rely on implicit PYTHONPATH overrides.
The legacy FastAPI module now lives under services/api/src/app, the edge CLI
under services/edge/src/pipeline, shared models under packages/contracts and
camera-local tracking/event serialization under packages/vision.

Run tests from the root. Preserve the existing HTTP routes while the next
milestones migrate persistence and authorization. API images include the API
and contracts only; edge tooling is independent. The former app and pipeline
paths are available in Git history, not duplicated in the active tree.

The web UI, worker, PostgreSQL migration and AI services are not represented
as finished components. Add them when their milestones deliver working code.
