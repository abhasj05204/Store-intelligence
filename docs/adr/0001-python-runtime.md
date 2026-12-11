# ADR 0001 — Python runtime and dependency management

Status: accepted; locked environment tests verified, container adoption pending CI.

Use Python 3.12 for the central application foundation. uv 0.10.0 manages
the environment from `pyproject.toml` and the checked-in universal lock.
Runtime and dev groups are separated. Candidate lock generated in Actions
run 48829708653 (job 150140469063); lock generation, `uv sync --locked`
and existing tests passed there. CI and Docker now require the lock.
Update dependencies by intentionally regenerating the lock and reviewing
the diff. No detector dependencies until D10 model and checkpoint evaluation.
