from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import aiosqlite

from services.api.src.app.metrics import get_store_metrics
from packages.contracts.src.contracts.models import AnomalyResponse, AnomalySeverity


async def get_anomalies(
    store_id: str, db: aiosqlite.Connection
) -> list[AnomalyResponse]:
    now = datetime.now(UTC)
    anomalies: list[AnomalyResponse] = []

    metrics = await get_store_metrics(store_id, db)

    if metrics.queue_depth > 10:
        anomalies.append(
            _anomaly(
                store_id=store_id,
                anomaly_type="BILLING_QUEUE_SPIKE",
                severity=AnomalySeverity.CRITICAL,
                description=(
                    f"Billing queue depth is {metrics.queue_depth} (critical threshold: 10)"
                ),
                suggested_action="Deploy additional staff to billing counter",
                detected_at=now,
            )
        )
    elif metrics.queue_depth > 5:
        anomalies.append(
            _anomaly(
                store_id=store_id,
                anomaly_type="BILLING_QUEUE_SPIKE",
                severity=AnomalySeverity.WARN,
                description=(
                    f"Billing queue depth is {metrics.queue_depth} (warning threshold: 5)"
                ),
                suggested_action="Deploy additional staff to billing counter",
                detected_at=now,
            )
        )

    # Purchase attribution and coverage-aware zone alerts are not available.
    # Do not interpret absence of observation as a business anomaly.

    return anomalies


def _anomaly(
    *,
    store_id: str,
    anomaly_type: str,
    severity: AnomalySeverity,
    description: str,
    suggested_action: str,
    detected_at: datetime,
) -> AnomalyResponse:
    return AnomalyResponse(
        anomaly_id=f"{store_id}_{anomaly_type}_{uuid4().hex[:8]}",
        type=anomaly_type,
        severity=severity,
        description=description,
        suggested_action=suggested_action,
        detected_at=detected_at,
    )
