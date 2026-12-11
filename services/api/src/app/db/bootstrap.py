"""Trusted local DBA utility for creating an organization and its first owner."""

from __future__ import annotations

import argparse
import asyncio
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from sqlalchemy import insert

from services.api.src.app.db.engine import postgres_engine
from services.api.src.app.db.schema import memberships, organizations


async def bootstrap(name: str, issuer: str, subject: str) -> UUID:
    if not name.strip() or len(name) > 200 or not subject.strip() or len(subject) > 255:
        raise ValueError("valid organization name and verified provider subject required")
    parsed = urlsplit(issuer)
    if parsed.scheme != "https" or not parsed.hostname or len(issuer) > 512:
        raise ValueError("issuer must be the configured HTTPS OIDC issuer")
    engine = postgres_engine()
    tenant_id = uuid4()
    try:
        async with engine.begin() as conn:
            await conn.execute(insert(organizations).values(tenant_id=tenant_id, name=name.strip()))
            await conn.execute(
                insert(memberships).values(
                    tenant_id=tenant_id, issuer=issuer, subject=subject, role="owner"
                )
            )
    finally:
        await engine.dispose()
    return tenant_id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--issuer", required=True)
    parser.add_argument("--subject", required=True)
    args = parser.parse_args()
    print(asyncio.run(bootstrap(args.name, args.issuer, args.subject)))


if __name__ == "__main__":
    main()
