# ADR 0001 — Python runtime and dependency management

Status: accepted design; lock generation and runtime validation pending.

Use Python 3.12 for the central application foundation. uv manages the local
environment and resolved dependencies through a checked-in lock. Runtime
dependencies and development checks are separate groups. CI resolves a
candidate lock on the dedicated development branch; the lock is reviewed
and committed before locked builds become the required default.

The original requirements files are transitional until the lock-backed
runtime and container have passed tests. No detection dependencies enter
the base environment until D10 evaluates the exact model and checkpoint.
