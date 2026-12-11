"""Separate authenticated central API; start with uvicorn --factory."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import jwt
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import delete, insert, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from packages.contracts.src.contracts.business import (
    ImportResult,
    Observation,
    ObservedMetrics,
    SaleRecord,
)
from services.api.src.app.db.coverage import RecordedCoverage, recorded_coverage
from services.api.src.app.db.engine import postgres_engine
from services.api.src.app.db.retail import (
    InvalidCamera,
    MissingStore,
    ReplayConflict,
    import_sales,
    ingest_observations,
    observed_metrics,
    require_store,
)
from services.api.src.app.db.schema import (
    camera_calibrations,
    cameras,
    memberships,
    organizations,
    store_assignments,
    stores,
    video_jobs,
)
from services.api.src.app.sales_csv import MAX_CSV_BYTES, parse_sales_csv
from services.api.src.app.security.db_scope import (
    identity_scope,
    require_restricted_role,
    tenant_scope,
)
from services.api.src.app.security.oidc import Identity, OIDCVerifier, TokenVerifier

ADMIN_ROLES = frozenset({"owner", "admin"})
WRITE_ROLES = frozenset({"owner", "admin", "operator"})


class StoreInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    timezone: str = Field(min_length=1, max_length=64)


class CameraInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)


class CalibrationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry_line_y: float = Field(gt=0, lt=1, allow_inf_nan=False)
    inbound_direction: Literal["up", "down"]


class AssignmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issuer: str = Field(min_length=1, max_length=512)
    subject: str = Field(min_length=1, max_length=255)


class ObservationBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[Observation] = Field(min_length=1, max_length=500)


class SalesBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    records: list[SaleRecord] = Field(min_length=1, max_length=500)


async def authorize(
    conn: AsyncConnection,
    identity: Identity,
    tenant_id: UUID,
    roles: frozenset[str] | None = None,
    store_id: UUID | None = None,
) -> str:
    await identity_scope(conn, identity)
    role = (
        await conn.execute(
            select(memberships.c.role).where(
                memberships.c.tenant_id == tenant_id,
                memberships.c.issuer == identity.issuer,
                memberships.c.subject == identity.subject,
            )
        )
    ).scalar_one_or_none()
    if role is None or (roles is not None and role not in roles):
        raise HTTPException(status_code=403, detail="insufficient tenant permissions")
    await tenant_scope(conn, tenant_id)
    if store_id is not None and role not in ADMIN_ROLES:
        assigned = await conn.execute(
            select(store_assignments.c.store_id).where(
                store_assignments.c.tenant_id == tenant_id,
                store_assignments.c.store_id == store_id,
                store_assignments.c.issuer == identity.issuer,
                store_assignments.c.subject == identity.subject,
            )
        )
        if assigned.scalar_one_or_none() is None:
            raise HTTPException(status_code=403, detail="store assignment required")
    return str(role)


def create_app(engine: AsyncEngine, verifier: TokenVerifier) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            async with engine.connect() as conn:
                await require_restricted_role(conn)
            yield
        finally:
            await engine.dispose()

    app = FastAPI(title="Store Intelligence Central API", version="0.1.0", lifespan=lifespan)
    bearer = HTTPBearer(auto_error=False)
    bearer_dependency = Depends(bearer)

    def current_identity(
        credentials: HTTPAuthorizationCredentials | None = bearer_dependency,
    ) -> Identity:
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise HTTPException(
                status_code=401,
                detail="bearer token required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            return verifier.verify(credentials.credentials)
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=401,
                detail="invalid access token",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

    identity_dependency = Depends(current_identity)

    @app.get("/health/ready")
    async def ready() -> dict[str, str]:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok"}

    @app.get("/api/v1/organizations")
    async def my_organizations(identity: Identity = identity_dependency):
        async with engine.connect() as conn:
            await identity_scope(conn, identity)
            rows = (
                (
                    await conn.execute(
                        select(organizations.c.tenant_id, organizations.c.name, memberships.c.role)
                        .join(memberships, organizations.c.tenant_id == memberships.c.tenant_id)
                        .where(
                            memberships.c.issuer == identity.issuer,
                            memberships.c.subject == identity.subject,
                        )
                        .order_by(organizations.c.name)
                    )
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]

    @app.get("/api/v1/organizations/{tenant_id}/stores")
    async def list_stores(tenant_id: UUID, identity: Identity = identity_dependency):
        async with engine.connect() as conn:
            role = await authorize(conn, identity, tenant_id)
            statement = select(stores.c.store_id, stores.c.name, stores.c.timezone).where(
                stores.c.tenant_id == tenant_id
            )
            if role not in ADMIN_ROLES:
                statement = statement.where(
                    stores.c.store_id.in_(
                        select(store_assignments.c.store_id).where(
                            store_assignments.c.tenant_id == tenant_id,
                            store_assignments.c.issuer == identity.issuer,
                            store_assignments.c.subject == identity.subject,
                        )
                    )
                )
            rows = (await conn.execute(statement.order_by(stores.c.name))).mappings().all()
        return [dict(row) for row in rows]

    @app.post("/api/v1/organizations/{tenant_id}/stores", status_code=201)
    async def create_store(
        tenant_id: UUID,
        payload: StoreInput,
        identity: Identity = identity_dependency,
    ):
        async with engine.begin() as conn:
            await authorize(conn, identity, tenant_id, ADMIN_ROLES)
            try:
                ZoneInfo(payload.timezone)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise HTTPException(status_code=422, detail="invalid IANA timezone") from exc
            store_id = uuid4()
            await conn.execute(
                insert(stores).values(
                    tenant_id=tenant_id,
                    store_id=store_id,
                    **payload.model_dump(),
                )
            )
        return {"store_id": store_id, **payload.model_dump()}

    @app.put("/api/v1/organizations/{tenant_id}/stores/{store_id}/assignments")
    async def grant_assignment(
        tenant_id: UUID,
        store_id: UUID,
        payload: AssignmentInput,
        identity: Identity = identity_dependency,
    ):
        async with engine.begin() as conn:
            await authorize(conn, identity, tenant_id, ADMIN_ROLES)
            try:
                await require_store(conn, tenant_id, store_id)
            except MissingStore as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            member = await conn.execute(
                select(memberships.c.role).where(
                    memberships.c.tenant_id == tenant_id,
                    memberships.c.issuer == payload.issuer,
                    memberships.c.subject == payload.subject,
                )
            )
            if member.scalar_one_or_none() not in {"operator", "viewer"}:
                raise HTTPException(status_code=422, detail="existing limited-role member required")
            await conn.execute(
                pg_insert(store_assignments)
                .values(tenant_id=tenant_id, store_id=store_id, **payload.model_dump())
                .on_conflict_do_nothing()
            )
        return {"assigned": True}

    @app.delete("/api/v1/organizations/{tenant_id}/stores/{store_id}/assignments")
    async def revoke_assignment(
        tenant_id: UUID,
        store_id: UUID,
        payload: AssignmentInput,
        identity: Identity = identity_dependency,
    ):
        async with engine.begin() as conn:
            await authorize(conn, identity, tenant_id, ADMIN_ROLES)
            await conn.execute(
                delete(store_assignments).where(
                    store_assignments.c.tenant_id == tenant_id,
                    store_assignments.c.store_id == store_id,
                    store_assignments.c.issuer == payload.issuer,
                    store_assignments.c.subject == payload.subject,
                )
            )
        return {"assigned": False}

    @app.get("/api/v1/organizations/{tenant_id}/stores/{store_id}/cameras")
    async def list_cameras(
        tenant_id: UUID,
        store_id: UUID,
        identity: Identity = identity_dependency,
    ):
        async with engine.connect() as conn:
            await authorize(conn, identity, tenant_id, store_id=store_id)
            try:
                await require_store(conn, tenant_id, store_id)
            except MissingStore as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            rows = (
                (
                    await conn.execute(
                        select(cameras.c.camera_id, cameras.c.name, cameras.c.enabled)
                        .where(cameras.c.tenant_id == tenant_id, cameras.c.store_id == store_id)
                        .order_by(cameras.c.name)
                    )
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]

    @app.post("/api/v1/organizations/{tenant_id}/stores/{store_id}/cameras", status_code=201)
    async def create_camera(
        tenant_id: UUID,
        store_id: UUID,
        payload: CameraInput,
        identity: Identity = identity_dependency,
    ):
        async with engine.begin() as conn:
            await authorize(conn, identity, tenant_id, ADMIN_ROLES)
            try:
                await require_store(conn, tenant_id, store_id)
            except MissingStore as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            camera_id = uuid4()
            await conn.execute(
                insert(cameras).values(
                    tenant_id=tenant_id,
                    store_id=store_id,
                    camera_id=camera_id,
                    name=payload.name,
                )
            )
        return {"camera_id": camera_id, "name": payload.name}

    @app.get("/api/v1/organizations/{tenant_id}/stores/{store_id}/cameras/{camera_id}/calibrations")
    async def list_calibrations(
        tenant_id: UUID,
        store_id: UUID,
        camera_id: UUID,
        identity: Identity = identity_dependency,
    ):
        async with engine.connect() as conn:
            await authorize(conn, identity, tenant_id, store_id=store_id)
            camera = await conn.execute(
                select(cameras.c.camera_id).where(
                    cameras.c.tenant_id == tenant_id,
                    cameras.c.store_id == store_id,
                    cameras.c.camera_id == camera_id,
                )
            )
            if camera.scalar_one_or_none() is None:
                raise HTTPException(status_code=404, detail="camera not found")
            rows = (
                (
                    await conn.execute(
                        select(camera_calibrations)
                        .where(
                            camera_calibrations.c.tenant_id == tenant_id,
                            camera_calibrations.c.store_id == store_id,
                            camera_calibrations.c.camera_id == camera_id,
                        )
                        .order_by(camera_calibrations.c.created_at.desc())
                        .limit(100)
                    )
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]

    @app.post(
        "/api/v1/organizations/{tenant_id}/stores/{store_id}/cameras/{camera_id}/calibrations",
        status_code=201,
    )
    async def create_calibration(
        tenant_id: UUID,
        store_id: UUID,
        camera_id: UUID,
        payload: CalibrationInput,
        identity: Identity = identity_dependency,
    ):
        async with engine.begin() as conn:
            await authorize(conn, identity, tenant_id, ADMIN_ROLES)
            camera = await conn.execute(
                select(cameras.c.camera_id).where(
                    cameras.c.tenant_id == tenant_id,
                    cameras.c.store_id == store_id,
                    cameras.c.camera_id == camera_id,
                    cameras.c.enabled.is_(True),
                )
            )
            if camera.scalar_one_or_none() is None:
                raise HTTPException(status_code=404, detail="enabled camera not found")
            calibration_id = uuid4()
            await conn.execute(
                insert(camera_calibrations).values(
                    tenant_id=tenant_id,
                    store_id=store_id,
                    camera_id=camera_id,
                    calibration_id=calibration_id,
                    **payload.model_dump(),
                )
            )
        return {"calibration_id": calibration_id, **payload.model_dump()}

    @app.post(
        "/api/v1/organizations/{tenant_id}/stores/{store_id}/events", response_model=ImportResult
    )
    async def post_events(
        tenant_id: UUID,
        store_id: UUID,
        payload: ObservationBatch,
        identity: Identity = identity_dependency,
    ) -> ImportResult:
        try:
            async with engine.begin() as conn:
                await authorize(conn, identity, tenant_id, WRITE_ROLES, store_id)
                return await ingest_observations(conn, tenant_id, store_id, payload.events)
        except MissingStore as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except InvalidCamera as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ReplayConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post(
        "/api/v1/organizations/{tenant_id}/stores/{store_id}/sales", response_model=ImportResult
    )
    async def post_sales(
        tenant_id: UUID,
        store_id: UUID,
        payload: SalesBatch,
        identity: Identity = identity_dependency,
    ) -> ImportResult:
        try:
            async with engine.begin() as conn:
                await authorize(conn, identity, tenant_id, ADMIN_ROLES)
                return await import_sales(conn, tenant_id, store_id, payload.records)
        except MissingStore as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ReplayConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post(
        "/api/v1/organizations/{tenant_id}/stores/{store_id}/sales/csv",
        response_model=ImportResult,
    )
    async def post_sales_csv(
        tenant_id: UUID,
        store_id: UUID,
        request: Request,
        identity: Identity = identity_dependency,
    ) -> ImportResult:
        async with engine.connect() as conn:
            await authorize(conn, identity, tenant_id, ADMIN_ROLES)
        if request.headers.get("content-type", "").split(";")[0].strip() != "text/csv":
            raise HTTPException(status_code=415, detail="expected text/csv")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_CSV_BYTES:
                raise HTTPException(status_code=413, detail="CSV exceeds 256 KiB")
            body.extend(chunk)
        try:
            records = parse_sales_csv(bytes(body))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        try:
            async with engine.begin() as conn:
                await authorize(conn, identity, tenant_id, ADMIN_ROLES)
                return await import_sales(conn, tenant_id, store_id, records)
        except MissingStore as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ReplayConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/v1/organizations/{tenant_id}/stores/{store_id}/video-jobs")
    async def list_video_jobs(
        tenant_id: UUID,
        store_id: UUID,
        identity: Identity = identity_dependency,
    ):
        async with engine.connect() as conn:
            await authorize(conn, identity, tenant_id, store_id=store_id)
            try:
                await require_store(conn, tenant_id, store_id)
            except MissingStore as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            rows = (
                (
                    await conn.execute(
                        select(
                            video_jobs.c.job_id,
                            video_jobs.c.camera_id,
                            video_jobs.c.calibration_id,
                            video_jobs.c.inbound_direction,
                            video_jobs.c.status,
                            video_jobs.c.attempts,
                            video_jobs.c.clip_start,
                            video_jobs.c.created_at,
                            video_jobs.c.finished_at,
                            video_jobs.c.frames_processed,
                            video_jobs.c.events_emitted,
                            video_jobs.c.error_code,
                        )
                        .where(
                            video_jobs.c.tenant_id == tenant_id,
                            video_jobs.c.store_id == store_id,
                        )
                        .order_by(video_jobs.c.created_at.desc(), video_jobs.c.job_id)
                        .limit(100)
                    )
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]

    @app.get(
        "/api/v1/organizations/{tenant_id}/stores/{store_id}/recorded-coverage",
        response_model=RecordedCoverage,
    )
    async def coverage(
        tenant_id: UUID,
        store_id: UUID,
        start: AwareDatetime,
        end: AwareDatetime,
        identity: Identity = identity_dependency,
    ) -> RecordedCoverage:
        try:
            async with engine.connect() as conn:
                await authorize(conn, identity, tenant_id, store_id=store_id)
                return await recorded_coverage(conn, tenant_id, store_id, start, end)
        except MissingStore as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get(
        "/api/v1/organizations/{tenant_id}/stores/{store_id}/metrics",
        response_model=ObservedMetrics,
    )
    async def metrics(
        tenant_id: UUID,
        store_id: UUID,
        start: AwareDatetime,
        end: AwareDatetime,
        identity: Identity = identity_dependency,
    ) -> ObservedMetrics:
        if not isinstance(start, datetime) or not isinstance(end, datetime):
            raise HTTPException(status_code=422, detail="timezone-aware timestamps required")
        if end <= start or end - start > timedelta(days=31):
            raise HTTPException(status_code=422, detail="use a positive window of at most 31 days")
        try:
            async with engine.connect() as conn:
                await authorize(conn, identity, tenant_id, store_id=store_id)
                return await observed_metrics(conn, tenant_id, store_id, start, end)
        except MissingStore as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return app


def create_central_app() -> FastAPI:
    verifier = OIDCVerifier(
        os.environ["OIDC_ISSUER"], os.environ["OIDC_AUDIENCE"], os.environ["OIDC_JWKS_URL"]
    )
    return create_app(postgres_engine(os.environ["API_POSTGRES_URL"]), verifier)
