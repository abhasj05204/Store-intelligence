from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import aiosqlite

from packages.contracts.src.contracts.models import EventType, StoreEvent

MAX_INGEST_BATCH = 500


def _default_db_path() -> str:
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        for prefix in ("sqlite+aiosqlite:///", "sqlite:///"):
            if database_url.startswith(prefix):
                return database_url[len(prefix) :]
        raise ValueError("Unsupported DATABASE_URL: prototype requires SQLite")
    return os.environ.get("STORE_INTEL_DB", "store_intelligence.db")

_CREATE_EVENTS = """
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    store_id TEXT NOT NULL,
    camera_id TEXT NOT NULL,
    visitor_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    zone_id TEXT,
    dwell_ms INTEGER,
    is_staff INTEGER NOT NULL,
    confidence REAL NOT NULL,
    metadata_json TEXT NOT NULL
);
"""

_CREATE_SESSIONS = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id INTEGER PRIMARY KEY AUTOINCREMENT,
    visitor_id TEXT NOT NULL,
    store_id TEXT NOT NULL,
    original_visitor_id TEXT,
    entry_time TEXT NOT NULL,
    exit_time TEXT,
    converted INTEGER NOT NULL DEFAULT 0
);
"""

_CREATE_POS = """
CREATE TABLE IF NOT EXISTS pos_transactions (
    transaction_id TEXT PRIMARY KEY,
    store_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    basket_value_inr REAL NOT NULL
);
"""

_CREATE_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_events_store_visitor_ts
    ON events (store_id, visitor_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_sessions_store_visitor_open
    ON sessions (store_id, visitor_id, exit_time);
CREATE INDEX IF NOT EXISTS idx_pos_store_ts
    ON pos_transactions (store_id, timestamp);
"""


def _utc_iso(dt: datetime) -> str:
    """UTC timestamp string compatible with SQLite datetime()."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def _event_row(event: StoreEvent) -> tuple[Any, ...]:
    return (
        str(event.event_id),
        event.store_id,
        event.camera_id,
        event.visitor_id,
        event.event_type.value,
        _utc_iso(event.timestamp),
        event.zone_id,
        event.dwell_ms,
        int(event.is_staff),
        event.confidence,
        json.dumps(event.metadata.model_dump()),
    )


async def init_db(db_path: str | None = None) -> None:
    path = db_path or _default_db_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    async with aiosqlite.connect(path) as db:
        await db.execute("PRAGMA foreign_keys = ON;")
        await db.executescript(
            _CREATE_EVENTS + _CREATE_SESSIONS + _CREATE_POS + _CREATE_INDEXES
        )
        await db.commit()


@asynccontextmanager
async def get_db(db_path: str | None = None) -> AsyncIterator[aiosqlite.Connection]:
    """Yield an aiosqlite connection; caller commits or rolls back."""
    path = db_path or _default_db_path()
    db = await aiosqlite.connect(path)
    db.row_factory = aiosqlite.Row
    try:
        await db.execute("PRAGMA foreign_keys = ON;")
        yield db
    finally:
        await db.close()


async def _insert_event(db: aiosqlite.Connection, event: StoreEvent) -> bool:
    cursor = await db.execute(
        """
        INSERT INTO events (
            event_id, store_id, camera_id, visitor_id, event_type,
            timestamp, zone_id, dwell_ms, is_staff, confidence, metadata_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(event_id) DO NOTHING
        """,
        _event_row(event),
    )
    return cursor.rowcount == 1


async def _open_session(
    db: aiosqlite.Connection,
    *,
    visitor_id: str,
    store_id: str,
    entry_time: datetime,
    original_visitor_id: str | None = None,
) -> None:
    await db.execute(
        """
        INSERT INTO sessions (
            visitor_id, store_id, original_visitor_id, entry_time, exit_time, converted
        ) SELECT ?, ?, ?, ?, NULL, 0
        WHERE NOT EXISTS (
            SELECT 1 FROM sessions WHERE visitor_id = ? AND store_id = ? AND exit_time IS NULL
        )
        """,
        (visitor_id, store_id, original_visitor_id, _utc_iso(entry_time), visitor_id, store_id),
    )


async def _close_open_session(
    db: aiosqlite.Connection,
    *,
    visitor_id: str,
    store_id: str,
    exit_time: datetime,
) -> None:
    await db.execute(
        """
        UPDATE sessions
        SET exit_time = ?
        WHERE session_id = (
            SELECT session_id FROM sessions
            WHERE visitor_id = ? AND store_id = ? AND exit_time IS NULL
              AND entry_time <= ?
            ORDER BY entry_time DESC
            LIMIT 1
        )
        """,
        (_utc_iso(exit_time), visitor_id, store_id, _utc_iso(exit_time)),
    )


async def _apply_session_side_effects(db: aiosqlite.Connection, event: StoreEvent) -> None:
    if event.is_staff:
        return

    if event.event_type == EventType.ENTRY:
        await _open_session(
            db,
            visitor_id=event.visitor_id,
            store_id=event.store_id,
            entry_time=event.timestamp,
        )
    elif event.event_type == EventType.REENTRY:
        await _open_session(
            db,
            visitor_id=event.visitor_id,
            store_id=event.store_id,
            entry_time=event.timestamp,
            original_visitor_id=event.visitor_id,
        )
    elif event.event_type == EventType.EXIT:
        await _close_open_session(
            db,
            visitor_id=event.visitor_id,
            store_id=event.store_id,
            exit_time=event.timestamp,
        )


async def ingest_events(
    events: list[StoreEvent],
    *,
    db_path: str | None = None,
) -> dict[str, Any]:
    """
    Ingest up to 500 store events. Duplicate event_id values are skipped without error.
    """
    if len(events) > MAX_INGEST_BATCH:
        return {
            "accepted": 0,
            "duplicates": 0,
            "errors": [
                {
                    "error": f"batch size {len(events)} exceeds maximum of {MAX_INGEST_BATCH}",
                }
            ],
        }

    accepted = 0
    duplicates = 0
    errors: list[dict[str, Any]] = []
    async with get_db(db_path) as db:
        for event in events:
            eid = str(event.event_id)
            try:
                inserted = await _insert_event(db, event)
                if not inserted:
                    await db.rollback()
                    duplicates += 1
                    continue
                await _apply_session_side_effects(db, event)
                await db.commit()
                accepted += 1
            except aiosqlite.Error:
                await db.rollback()
                errors.append({"event_id": eid, "error": "event persistence failed"})

    return {"accepted": accepted, "duplicates": duplicates, "errors": errors}
