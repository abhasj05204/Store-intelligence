"""Tenant-scoped writes and observed-period aggregates for the central API."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from packages.contracts.src.contracts.business import (
    ImportResult,
    Observation,
    ObservedMetrics,
    SaleRecord,
)
from services.api.src.app.db.schema import cameras, detection_events, pos_transactions, stores


class MissingStore(LookupError):
    pass


class InvalidCamera(ValueError):
    pass


class ReplayConflict(ValueError):
    pass


async def require_store(conn: AsyncConnection, tenant_id: UUID, store_id: UUID) -> None:
    result = await conn.execute(
        select(stores.c.store_id).where(
            stores.c.tenant_id == tenant_id, stores.c.store_id == store_id
        )
    )
    if result.scalar_one_or_none() is None:
        raise MissingStore("store not found")


async def ingest_observations(
    conn: AsyncConnection, tenant_id: UUID, store_id: UUID, observations: list[Observation]
) -> ImportResult:
    await require_store(conn, tenant_id, store_id)
    camera_ids = {observation.camera_id for observation in observations}
    result = await conn.execute(
        select(cameras.c.camera_id).where(
            cameras.c.tenant_id == tenant_id,
            cameras.c.store_id == store_id,
            cameras.c.enabled.is_(True),
            cameras.c.camera_id.in_(camera_ids),
        )
    )
    if set(result.scalars()) != camera_ids:
        raise InvalidCamera("one or more cameras are not enabled for this store")
    accepted = 0
    for observation in observations:
        values = observation.model_dump() | {"tenant_id": tenant_id, "store_id": store_id}
        statement = (
            insert(detection_events)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["tenant_id", "event_id"])
            .returning(detection_events.c.event_id)
        )
        inserted = (await conn.execute(statement)).scalar_one_or_none()
        if inserted is not None:
            accepted += 1
        else:
            existing = (
                (
                    await conn.execute(
                        select(detection_events).where(
                            detection_events.c.tenant_id == tenant_id,
                            detection_events.c.event_id == observation.event_id,
                        )
                    )
                )
                .mappings()
                .one()
            )
            if any(existing[key] != value for key, value in values.items()):
                raise ReplayConflict("event ID reused with different data")
    return ImportResult(accepted=accepted, duplicates=len(observations) - accepted)


async def import_sales(
    conn: AsyncConnection, tenant_id: UUID, store_id: UUID, records: list[SaleRecord]
) -> ImportResult:
    await require_store(conn, tenant_id, store_id)
    accepted = 0
    for record in records:
        values = record.model_dump() | {"tenant_id": tenant_id, "store_id": store_id}
        statement = (
            insert(pos_transactions)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["tenant_id", "store_id", "external_id"])
            .returning(pos_transactions.c.external_id)
        )
        inserted = (await conn.execute(statement)).scalar_one_or_none()
        if inserted is not None:
            accepted += 1
        else:
            existing = (
                (
                    await conn.execute(
                        select(pos_transactions).where(
                            pos_transactions.c.tenant_id == tenant_id,
                            pos_transactions.c.store_id == store_id,
                            pos_transactions.c.external_id == record.external_id,
                        )
                    )
                )
                .mappings()
                .one()
            )
            if any(existing[key] != value for key, value in values.items()):
                raise ReplayConflict("transaction ID reused with different data")
    return ImportResult(accepted=accepted, duplicates=len(records) - accepted)


def exact_integer(value: object) -> int:
    if not isinstance(value, (int, Decimal)):
        raise RuntimeError("unexpected non-integral database aggregate")
    if value != int(value):
        raise RuntimeError("unexpected fractional database aggregate")
    return int(value)


async def observed_metrics(
    conn: AsyncConnection, tenant_id: UUID, store_id: UUID, start: datetime, end: datetime
) -> ObservedMetrics:
    await require_store(conn, tenant_id, store_id)
    entries = (
        await conn.execute(
            select(func.count())
            .select_from(detection_events)
            .where(
                detection_events.c.tenant_id == tenant_id,
                detection_events.c.store_id == store_id,
                detection_events.c.event_type == "ENTRY",
                detection_events.c.is_staff.is_(False),
                detection_events.c.observed_at >= start,
                detection_events.c.observed_at < end,
            )
        )
    ).scalar_one()
    sales, refunds, net = (
        await conn.execute(
            select(
                func.coalesce(func.sum(case((pos_transactions.c.kind == "sale", 1), else_=0)), 0),
                func.coalesce(func.sum(case((pos_transactions.c.kind == "refund", 1), else_=0)), 0),
                func.coalesce(func.sum(pos_transactions.c.amount_minor), 0),
            ).where(
                pos_transactions.c.tenant_id == tenant_id,
                pos_transactions.c.store_id == store_id,
                pos_transactions.c.occurred_at >= start,
                pos_transactions.c.occurred_at < end,
            )
        )
    ).one()
    return ObservedMetrics(
        start=start,
        end=end,
        observed_entries=int(entries),
        sales_count=exact_integer(sales),
        refund_count=exact_integer(refunds),
        net_sales_minor=exact_integer(net),
        transaction_to_visit_ratio=exact_integer(sales) / entries if entries else None,
    )
