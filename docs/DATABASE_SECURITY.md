# Database isolation for central HTTP API

Apply migrations using the schema owner (POSTGRES_URL), then run
infra/postgres/api-role.sql as the schema administrator. Provision a separate
login inheriting retail_api privileges with a strong secret outside Git.
Set API_POSTGRES_URL to that login's postgresql+asyncpg URL. Do not reuse
the migration or worker credentials for HTTP. API startup rejects owners,
privileged roles, missing RLS and absent restricted-role membership.

A verified access token establishes transaction-local issuer/subject.
Membership lookup happens before setting the requested tenant context.
Policies restrict business rows to that context; no context means no rows.
Application role and store-assignment checks remain mandatory. The
database policy is defense against missing tenant predicates, not arbitrary
SQL execution by a compromised API login: custom settings are writable
by that login. This is tenant RLS, not a complete store-level SQL policy.
No FORCE RLS is applied: schema-owner migration operations bypass RLS.
The worker now uses a separate restricted role. Apply worker-role.sql
and provision a dedicated login inheriting retail_worker, then set
WORKER_POSTGRES_URL. It intentionally sees cross-tenant camera and queue
rows for scheduling, and can insert observations and update job lifecycle
columns. It cannot read POS or membership tables. It is not a tenant-
isolated edge credential; keep it in a trusted private process. Audit
actual deployment grants before commercial use.

CI exercises the API with a real restricted login, including denied
cross-tenant writes, unscoped queries and pool transaction cleanup.
