# ADR 0003 — Central PostgreSQL persistence

D06 has started with the asynchronous SQLAlchemy engine, Alembic and the
first tenant-scoped configuration schema. The foreign key from cameras to
stores includes the tenant ID, so a camera cannot refer to another tenant's
store. Composite keys alone do not authorize a user or isolate reads.

Use a disposable local PostgreSQL database for development. Set POSTGRES_URL
to a postgresql+asyncpg URL and run `uv run --locked alembic upgrade head`.
Never point integration tests at production data. CI creates a disposable
PostgreSQL service, checks upgrade/downgrade and runs cross-tenant reference
tests.

The existing API still uses SQLite and has no authentication. It is not
switched to PostgreSQL until persistence adapters, migration of eligible
data, authorization and integration tests are implemented. Events, sessions,
POS and jobs require subsequent schema revisions.
