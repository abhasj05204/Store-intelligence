from __future__ import annotations

import aiosqlite

from packages.contracts.src.contracts.models import FunnelResponse


def _safe_dropoff(from_count: int, to_count: int) -> float:
    return (from_count - to_count) / from_count * 100 if from_count else 0.0


async def get_store_funnel(store_id: str, db: aiosqlite.Connection) -> FunnelResponse:
    # Each successive stage must occur in order within an observed session.
    # A visit can be counted only once per anonymous visitor per UTC day.
    cur = await db.execute(
        """WITH entry AS (
               SELECT session_id, store_id, visitor_id, entry_time, exit_time
               FROM sessions WHERE store_id = ? AND date(entry_time) = date('now')
           ), zone AS (
               SELECT s.*, MIN(e.timestamp) AS zone_time
               FROM entry s JOIN events e
                 ON e.store_id = s.store_id AND e.visitor_id = s.visitor_id
                AND e.event_type = 'ZONE_ENTER' AND e.is_staff = 0
                AND e.timestamp >= s.entry_time
                AND date(e.timestamp) = date('now')
                AND (s.exit_time IS NULL OR e.timestamp <= s.exit_time)
               GROUP BY s.session_id
           ), billing AS (
               SELECT DISTINCT z.visitor_id FROM zone z JOIN events e
                 ON e.store_id = z.store_id AND e.visitor_id = z.visitor_id
                AND e.event_type = 'BILLING_QUEUE_JOIN' AND e.is_staff = 0
                AND e.timestamp >= z.zone_time AND date(e.timestamp) = date('now')
                AND (z.exit_time IS NULL OR e.timestamp <= z.exit_time)
           )
           SELECT (SELECT COUNT(DISTINCT visitor_id) FROM entry),
                  (SELECT COUNT(DISTINCT visitor_id) FROM zone),
                  (SELECT COUNT(DISTINCT visitor_id) FROM billing)""",
        (store_id,),
    )
    row = await cur.fetchone()
    if row is None:
        raise RuntimeError("funnel aggregation returned no row")
    entries, zones, billing = row
    return FunnelResponse(
        entry_count=entries,
        zone_visit_count=zones,
        billing_queue_count=billing,
        purchase_count=None,
        dropoff_percentages={
            "entry_to_zone": _safe_dropoff(entries, zones),
            "zone_to_billing": _safe_dropoff(zones, billing),
        },
    )
