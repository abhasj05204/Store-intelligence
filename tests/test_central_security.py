"""Signed-token and tenant authorization integration tests."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, insert

from services.api.src.app.central import create_app
from services.api.src.app.db.engine import postgres_engine
from services.api.src.app.db.schema import (
    camera_calibrations,
    cameras,
    detection_events,
    memberships,
    organizations,
    pos_transactions,
    stores,
)
from services.api.src.app.security.oidc import verify_signed_token

ISSUER = "https://issuer.example.invalid"
AUDIENCE = "retail-api"


@pytest.fixture
def signer():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class Verifier:
        def verify(self, token):
            return verify_signed_token(token, key.public_key(), ISSUER, AUDIENCE)

    def issue(subject="owner", **overrides):
        now = datetime.now(UTC)
        claims = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": subject,
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "token_use": "access",
        }
        claims.update(overrides)
        return jwt.encode(claims, key, algorithm="RS256")

    return Verifier(), issue


def test_reject_invalid_signed_claims(signer):
    verifier, issue = signer
    assert verifier.verify(issue()).subject == "owner"
    for overrides in [
        {"aud": "wrong-api"},
        {"iss": "https://other.invalid"},
        {"exp": datetime.now(UTC) - timedelta(minutes=1)},
        {"token_use": "id"},
        {"sub": ""},
    ]:
        with pytest.raises(jwt.PyJWTError):
            verifier.verify(issue(**overrides))
    with pytest.raises(jwt.PyJWTError):
        verifier.verify(jwt.encode({"sub": "owner"}, "not-a-public-key", algorithm="HS256"))


@pytest_asyncio.fixture
async def central_db(signer):
    url = os.environ.get("TEST_POSTGRES_URL")
    if not url:
        pytest.skip("requires a disposable PostgreSQL integration database")
    api_url = os.environ.get("TEST_API_POSTGRES_URL")
    if not api_url:
        pytest.fail("restricted API integration login is required with TEST_POSTGRES_URL")
    engine = postgres_engine(url)
    api_engine = postgres_engine(api_url)
    tenant, other = uuid4(), uuid4()
    verifier, issue = signer
    try:
        async with engine.begin() as conn:
            await conn.execute(
                insert(organizations),
                [
                    {"tenant_id": tenant, "name": "First"},
                    {"tenant_id": other, "name": "Second"},
                ],
            )
            await conn.execute(
                insert(memberships),
                [
                    {"tenant_id": tenant, "issuer": ISSUER, "subject": "owner", "role": "owner"},
                    {"tenant_id": tenant, "issuer": ISSUER, "subject": "viewer", "role": "viewer"},
                    {"tenant_id": other, "issuer": ISSUER, "subject": "other", "role": "owner"},
                ],
            )
        app = create_app(api_engine, verifier)
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
        ):
            yield client, issue, tenant, other
    finally:
        async with engine.begin() as conn:
            for table in (
                detection_events,
                pos_transactions,
                camera_calibrations,
                cameras,
                stores,
                memberships,
                organizations,
            ):
                await conn.execute(delete(table).where(table.c.tenant_id.in_([tenant, other])))
        await engine.dispose()


@pytest.mark.asyncio
async def test_authentication_roles_and_store_scoping(central_db):
    client, issue, tenant, other = central_db
    path = f"/api/v1/organizations/{tenant}/stores"
    owner = {"Authorization": f"Bearer {issue()}"}
    viewer = {"Authorization": f"Bearer {issue('viewer')}"}
    outsider = {"Authorization": f"Bearer {issue('other')}"}
    payload = {"name": "Branch", "timezone": "Asia/Kolkata"}
    assert (await client.get(path)).status_code == 401
    assert (await client.get(path, headers={"Authorization": "Bearer invalid"})).status_code == 401
    assert (await client.get(path, headers=outsider)).status_code == 403
    assert (await client.post(path, headers=viewer, json=payload)).status_code == 403
    assert (
        await client.post(path, headers=owner, json={**payload, "timezone": "invalid"})
    ).status_code == 422
    response = await client.post(path, headers=owner, json=payload)
    assert response.status_code == 201
    store_id = response.json()["store_id"]
    assert (await client.get(path, headers=viewer)).json() == []
    assignment = {"issuer": ISSUER, "subject": "viewer"}
    assignment_path = f"{path}/{store_id}/assignments"
    assert (await client.put(assignment_path, headers=viewer, json=assignment)).status_code == 403
    assert (await client.put(assignment_path, headers=owner, json=assignment)).status_code == 200
    assert (await client.get(path, headers=viewer)).json()[0]["store_id"] == store_id
    assert (
        await client.get(f"/api/v1/organizations/{other}/stores", headers=owner)
    ).status_code == 403
    assert (
        await client.post(f"{path}/{store_id}/cameras", headers=owner, json={"name": "Door"})
    ).status_code == 201
    assert (
        await client.get(
            f"/api/v1/organizations/{other}/stores/{store_id}/cameras", headers=outsider
        )
    ).status_code == 404
    assert len((await client.get("/api/v1/organizations", headers=owner)).json()) == 1
    assert (
        await client.request("DELETE", assignment_path, headers=owner, json=assignment)
    ).status_code == 200
    assert (await client.get(f"{path}/{store_id}/cameras", headers=viewer)).status_code == 403
    assert (await client.get(path, headers=viewer)).json() == []


@pytest.mark.asyncio
async def test_central_api_events_csv_and_metrics_workflow(central_db):
    client, issue, tenant, _ = central_db
    path = f"/api/v1/organizations/{tenant}/stores"
    owner = {"Authorization": f"Bearer {issue()}"}
    viewer = {"Authorization": f"Bearer {issue('viewer')}"}
    created = await client.post(
        path, headers=owner, json={"name": "Workflow store", "timezone": "Asia/Kolkata"}
    )
    assert created.status_code == 201
    store_path = f"{path}/{created.json()['store_id']}"
    camera = await client.post(store_path + "/cameras", headers=owner, json={"name": "Entrance"})
    assert camera.status_code == 201
    stamp = "2026-12-10T09:30:00+05:30"
    payload = {
        "events": [
            {
                "event_id": str(uuid4()),
                "camera_id": camera.json()["camera_id"],
                "visitor_id": "temporary",
                "event_type": "ENTRY",
                "observed_at": stamp,
                "confidence": 0.9,
            }
        ]
    }
    assert (
        await client.post(store_path + "/events", headers=viewer, json=payload)
    ).status_code == 403
    response = await client.post(store_path + "/events", headers=owner, json=payload)
    assert response.status_code == 200
    assert response.json() == {"accepted": 1, "duplicates": 0}
    assert (await client.post(store_path + "/events", headers=owner, json=payload)).json() == {
        "accepted": 0,
        "duplicates": 1,
    }
    csv_data = (
        "external_id,occurred_at,amount_inr,kind\n"
        f"sale-1,{stamp},199.99,sale\n"
        f"refund-1,{stamp},-50.00,refund\n"
    )
    csv_headers = {**owner, "Content-Type": "text/csv"}
    imported = await client.post(store_path + "/sales/csv", headers=csv_headers, content=csv_data)
    assert imported.status_code == 200
    assert imported.json() == {"accepted": 2, "duplicates": 0}
    params = {"start": "2026-12-10T00:00:00Z", "end": "2026-12-11T00:00:00Z"}
    assert (
        await client.get(store_path + "/metrics", headers=viewer, params=params)
    ).status_code == 403
    assert (
        await client.put(
            store_path + "/assignments",
            headers=owner,
            json={"issuer": ISSUER, "subject": "viewer"},
        )
    ).status_code == 200
    response = await client.get(store_path + "/metrics", headers=viewer, params=params)
    assert response.status_code == 200
    metrics = response.json()
    assert metrics["observed_entries"] == 1
    assert metrics["net_sales_minor"] == 14999
    assert metrics["conversion_rate"] is None
    assert metrics["coverage_verified"] is False
    coverage = await client.get(store_path + "/recorded-coverage", headers=viewer, params=params)
    assert coverage.status_code == 200
    assert coverage.json()["coverage_verified"] is False
    assert coverage.json()["cameras"][0]["processed_span_seconds"] == 0
    assert coverage.json()["cameras"][0]["successful_clips"] == 0
    assert (
        await client.get(store_path + "/recorded-coverage", headers={}, params=params)
    ).status_code == 401


@pytest.mark.asyncio
async def test_calibration_versions_require_admin(central_db):
    client, issue, tenant, _ = central_db
    path = f"/api/v1/organizations/{tenant}/stores"
    owner = {"Authorization": f"Bearer {issue()}"}
    viewer = {"Authorization": f"Bearer {issue('viewer')}"}
    store = await client.post(path, headers=owner, json={"name": "Cal", "timezone": "UTC"})
    store_path = f"{path}/{store.json()['store_id']}"
    camera = await client.post(store_path + "/cameras", headers=owner, json={"name": "Door"})
    endpoint = f"{store_path}/cameras/{camera.json()['camera_id']}/calibrations"
    payload = {"entry_line_y": 0.6, "inbound_direction": "down"}
    assert (await client.post(endpoint, headers=viewer, json=payload)).status_code == 403
    assert (
        await client.post(endpoint, headers=owner, json={**payload, "entry_line_y": 1.5})
    ).status_code == 422
    first = await client.post(endpoint, headers=owner, json=payload)
    second = await client.post(endpoint, headers=owner, json={**payload, "entry_line_y": 0.4})
    assert first.status_code == second.status_code == 201
    assert first.json()["calibration_id"] != second.json()["calibration_id"]
    assert (await client.get(endpoint, headers=viewer)).status_code == 403
    versions = (await client.get(endpoint, headers=owner)).json()
    assert {v["entry_line_y"] for v in versions} == {0.4, 0.6}
