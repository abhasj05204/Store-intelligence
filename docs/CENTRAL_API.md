# Central API development

Start the central API only after migrating a disposable PostgreSQL database
and configuring an approved OIDC access-token issuer. No default credentials,
development token or unauthenticated fallback are accepted by this API.

```bash
uv run --locked alembic upgrade head
uv run --locked uvicorn services.api.src.app.central:create_central_app --factory --host 127.0.0.1 --port 8001
```

Required environment: API_POSTGRES_URL, OIDC_ISSUER, OIDC_AUDIENCE, OIDC_JWKS_URL.
Use POSTGRES_URL only for migrations and trusted administration. Provision the restricted login as described in [database security](DATABASE_SECURITY.md).
Access tokens must be RS256 signed, include issuer, audience, subject,
expiration and issued-at claims. Configure the provider to issue access
tokens with the intended API audience; provider-specific claims and
integration testing are still required. Bootstrap organization and owner
membership through a trusted database administrator; public onboarding
and user invitations are not implemented.

The API scopes every business operation to an explicit tenant membership
and store. Owner/admin can create stores, cameras and import sales;
operators can ingest observations; viewers can read authorized data.
Cross-tenant reference constraints and tenant RLS complement application-level
store assignments. Device credentials and production security validation remain open. No raw footage, passwords, or personal
identifiers should be submitted.

Metrics are based on supplied observations and sales records over a
half-open UTC interval (up to 31 days). Exact INR minor units, refund
records and replay protection are supported. Transaction-to-visit ratio
is not individual shopper conversion; data coverage is not yet verified.
The older SQLite API remains a separate local-only prototype.

## POS CSV upload

POST /api/v1/organizations/{tenant_id}/stores/{store_id}/sales/csv
with Content-Type: text/csv. Maximum 256 KiB and 500 rows. Header:
`external_id,occurred_at,amount_inr,kind`. Use explicit timestamp offsets,
positive sale amounts, negative refund amounts and no more than two decimal
places. Each batch is atomic; conflicting external IDs fail with 409.
Real POS connectors, adjustment lineage and reconciliation reports remain open.

## Trusted owner bootstrap (local development)

After migrations, the database administrator can explicitly create the
first organization and grant ownership to a subject already verified with
the configured identity provider. The CLI has database write privileges;
never expose it as an unauthenticated web endpoint.

```bash
uv run --locked python -m services.api.src.app.db.bootstrap \
  --name "Development organization" --issuer "https://your-approved-issuer" \
  --subject "verified-provider-subject"
```

This returns the new tenant UUID. Configure real provider-issued access
tokens before accessing the central API; this command creates no credentials.
