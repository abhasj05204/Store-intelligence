from __future__ import annotations

import aiosqlite

from packages.contracts.src.contracts.models import (
    HeatmapResponse,
    MetricsResponse,
    ZoneHeatmapEntry,
)


def _safe_rate(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


async def get_store_metrics(store_id: str, db: aiosqlite.Connection) -> MetricsResponse:
    cur = await db.execute(
        """SELECT COUNT(DISTINCT visitor_id) FROM sessions
           WHERE store_id = ? AND date(entry_time) = date('now')""",
        (store_id,),
    )
    row = await cur.fetchone()
    if row is None:
        raise RuntimeError("visitor aggregation returned no row")
    unique_visitors = row[0]

    cur = await db.execute(
        """SELECT zone_id, AVG(dwell_ms) FROM events
           WHERE store_id = ? AND event_type = 'ZONE_EXIT'
             AND zone_id IS NOT NULL AND dwell_ms IS NOT NULL
             AND date(timestamp) = date('now') AND is_staff = 0
           GROUP BY zone_id""",
        (store_id,),
    )
    dwell = {row[0]: float(row[1]) for row in await cur.fetchall()}

    # Only observed recent queue joins remain active. EXIT and abandonment
    # terminate a queue observation; service completion is not yet observable.
    cur = await db.execute(
        """WITH latest AS (
               SELECT visitor_id, event_type, timestamp,
                      ROW_NUMBER() OVER (
                         PARTITION BY visitor_id ORDER BY timestamp DESC, rowid DESC
                      ) AS rn
               FROM events
               WHERE store_id = ? AND is_staff = 0
                 AND event_type IN ('BILLING_QUEUE_JOIN', 'BILLING_QUEUE_ABANDON', 'EXIT')
                 AND date(timestamp) = date('now') AND timestamp <= datetime('now')
           )
           SELECT COUNT(*) FROM latest
           WHERE rn = 1 AND event_type = 'BILLING_QUEUE_JOIN'
             AND timestamp >= datetime('now', '-30 minutes')""",
        (store_id,),
    )
    row = await cur.fetchone()
    if row is None:
        raise RuntimeError("queue aggregation returned no row")
    queue_depth = row[0]

    # Count transitions rather than repeated joins/abandons; an orphan abandon
    # cannot inflate the numerator. The result is a same-day observation proxy.
    cur = await db.execute(
        """WITH states AS (
               SELECT event_type,
                      LAG(event_type) OVER (
                        PARTITION BY visitor_id ORDER BY timestamp, rowid
                      ) AS previous
               FROM events
               WHERE store_id = ? AND is_staff = 0
                 AND date(timestamp) = date('now')
                 AND timestamp <= datetime('now')
                 AND event_type IN ('BILLING_QUEUE_JOIN', 'BILLING_QUEUE_ABANDON', 'EXIT')
           )
           SELECT SUM(CASE WHEN event_type = 'BILLING_QUEUE_JOIN'
                           AND COALESCE(previous, '') != 'BILLING_QUEUE_JOIN' THEN 1 ELSE 0 END),
                  SUM(CASE WHEN event_type = 'BILLING_QUEUE_ABANDON'
                           AND previous = 'BILLING_QUEUE_JOIN' THEN 1 ELSE 0 END)
           FROM states""",
        (store_id,),
    )
    row = await cur.fetchone()
    if row is None:
        raise RuntimeError("queue transition aggregation returned no row")
    joins, abandons = row
    return MetricsResponse(
        unique_visitors=int(unique_visitors),
        conversion_rate=None,
        avg_dwell_per_zone=dwell,
        queue_depth=int(queue_depth),
        abandonment_rate=_safe_rate(int(abandons or 0), int(joins or 0)),
    )


async def get_store_heatmap(store_id: str, db: aiosqlite.Connection) -> HeatmapResponse:
    cur = await db.execute(
        """SELECT zone_id,
                  SUM(CASE WHEN event_type = 'ZONE_ENTER' THEN 1 ELSE 0 END),
                  AVG(CASE WHEN event_type = 'ZONE_EXIT' THEN dwell_ms END),
                  AVG(CASE WHEN event_type = 'ZONE_ENTER' THEN confidence END)
           FROM events
           WHERE store_id = ? AND date(timestamp) = date('now') AND is_staff = 0
             AND zone_id IS NOT NULL AND event_type IN ('ZONE_ENTER', 'ZONE_EXIT')
           GROUP BY zone_id
           HAVING SUM(CASE WHEN event_type = 'ZONE_ENTER' THEN 1 ELSE 0 END) > 0""",
        (store_id,),
    )
    rows = await cur.fetchall()
    if not rows:
        return HeatmapResponse(zones=[])
    max_freq = max(int(row[1]) for row in rows)
    return HeatmapResponse(
        zones=[
            ZoneHeatmapEntry(
                zone_id=zone_id,
                visit_frequency=int(freq),
                avg_dwell_ms=float(avg_dwell or 0),
                normalized_score=round(int(freq) / max_freq * 100, 2),
                data_confidence=int(freq) >= 5 and float(avg_confidence or 0) >= 0.5,
            )
            for zone_id, freq, avg_dwell, avg_confidence in rows
        ]
    )
