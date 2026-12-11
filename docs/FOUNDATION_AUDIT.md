# D01 — Foundation audit

Baseline: `76363d079796736efa90a4b4f3f9079eccdb12cb` (main, 2026-06-04).

The repository is an experimental FastAPI/SQLite prototype, not a production or real video analytics release. Preserve the baseline in Git history. Do not deploy the unauthenticated API publicly or ingest customer footage until appropriate access, privacy and licensing gates are satisfied.

## Findings and follow-up

| Finding | Milestone |
|---|---|
| Tracked local SQLite database and compiled Python caches | D01 remove from active tree; history review pending |
| Invalid dependency file and Bash clip loop | D02 |
| Detection and tracker integration are placeholders; undefined variable | D02 fail closed; actual inference D10 |
| Implicit synthetic fallback can misrepresent real processing | D02 explicit simulation only |
| Unsafe POS-to-visitor attribution, incomplete queue and dwell semantics | D03 |
| Tests encode assumptions requiring correction; no verified CI | D03–D04 |
| No frontend, authentication, tenant isolation or live camera pipeline | D06–D16 |
| No confirmed commercial model/checkpoint license or real footage benchmark | D10 gate |

## Data handling

Remove generated files from the active Git tree and ignore local datasets, videos, model weights, secrets and database files. Historical commits still contain the database; its contents have not been verified by this text-only repository audit. Repository owner must review it and decide whether restricted access or coordinated history remediation is required. Do not force-push or rewrite history as part of routine cleanup.

## Verification

D01 is a source audit and cleanup. Runtime tests, security scans and Docker verification are separate gates, not implied by this commit. All subsequent changes should use scoped pull requests with observed test results and documented limitations.
