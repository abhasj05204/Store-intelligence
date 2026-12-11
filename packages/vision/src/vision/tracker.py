"""Camera-local event state machine for externally supplied tracking rows.

This is not an object detector or a multi-object tracking algorithm. It must
only receive observations from a real tracker once D10 integrates inference.
The default entrance direction is from below the line to above the line.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from uuid import uuid4

DEFAULT_ZONES: dict[str, tuple[float, float, float, float]] = {
    "ENTRY": (0.0, 0.45, 1.0, 0.65),
    "SKINCARE": (0.0, 0.0, 0.5, 0.45),
    "HAIRCARE": (0.5, 0.0, 1.0, 0.45),
    "BILLING": (0.0, 0.65, 1.0, 1.0),
}


@dataclass
class TrackState:
    visitor_id: str
    last_y: float
    last_ms: float
    zone: str | None
    entered: bool = False
    zone_enter_ms: float | None = None
    last_dwell_ms: float | None = None
    sequence: int = 0


class Tracker:
    def __init__(
        self,
        zones: dict[str, tuple[float, float, float, float]] | None = None,
        entry_line_y: float = 0.55,
        inbound_direction: str = "up",
    ):
        if not 0 < entry_line_y < 1:
            raise ValueError("entry_line_y must be between 0 and 1")
        if inbound_direction not in {"up", "down"}:
            raise ValueError("inbound direction must be up or down")
        self.inbound_direction = inbound_direction
        self.zones = DEFAULT_ZONES.copy() if zones is None else dict(zones)
        self.entry_line_y = entry_line_y
        self._tracks: dict[int, TrackState] = {}

    def _zone_for(self, x: float, y: float) -> str | None:
        for name, (x1, y1, x2, y2) in self.zones.items():
            if x1 <= x <= x2 and y1 <= y <= y2:
                return name
        return None

    def update(
        self,
        track_id: int,
        bbox: tuple[float, float, float, float],
        conf: float,
        frame_w: int,
        frame_h: int,
        ts_offset_ms: float,
        is_staff: bool,
    ) -> list[dict]:
        x1, y1, x2, y2 = bbox
        if (
            frame_w <= 0
            or frame_h <= 0
            or not all(isfinite(v) for v in (*bbox, conf, ts_offset_ms))
            or not 0 <= conf <= 1
            or ts_offset_ms < 0
            or x2 <= x1
            or y2 <= y1
        ):
            raise ValueError("invalid tracking observation")
        x = (x1 + x2) / (2 * frame_w)
        y = (y1 + y2) / (2 * frame_h)
        zone = self._zone_for(x, y)
        if track_id not in self._tracks:
            self._tracks[track_id] = TrackState(
                str(uuid4()),
                y,
                ts_offset_ms,
                zone,
            )
            # First sighting is not a confirmed crossing or a zone entry.
            return []

        state = self._tracks[track_id]
        if ts_offset_ms < state.last_ms:
            raise ValueError("tracking observations must be ordered")
        events: list[dict] = []

        def emit(kind: str, zone_id: str | None = None, dwell: int = 0) -> None:
            state.sequence += 1
            events.append(
                {
                    "_ts_offset_ms": ts_offset_ms,
                    "event_type": kind,
                    "visitor_id": state.visitor_id,
                    "zone_id": zone_id,
                    "dwell_ms": dwell,
                    "is_staff": is_staff,
                    "confidence": round(conf, 4),
                    "metadata": {
                        "queue_depth": None,
                        "sku_zone": zone_id,
                        "session_seq": state.sequence,
                    },
                }
            )

        inbound = state.last_y > self.entry_line_y >= y
        outbound = state.last_y <= self.entry_line_y < y
        if self.inbound_direction == "down":
            inbound, outbound = outbound, inbound
        if inbound and not state.entered:
            state.visitor_id = str(uuid4())
            state.sequence = 0
            state.entered = True
            emit("ENTRY")

        if state.entered and zone != state.zone:
            if state.zone is not None and state.zone_enter_ms is not None:
                emit("ZONE_EXIT", state.zone, int(ts_offset_ms - state.zone_enter_ms))
            state.zone_enter_ms = None
            state.last_dwell_ms = None
            if zone is not None and not outbound:
                emit("ZONE_ENTER", zone)
                state.zone_enter_ms = ts_offset_ms
                state.last_dwell_ms = ts_offset_ms
        elif inbound and state.entered and zone is not None:
            emit("ZONE_ENTER", zone)
            state.zone_enter_ms = ts_offset_ms
            state.last_dwell_ms = ts_offset_ms

        if (
            state.entered
            and not outbound
            and zone is not None
            and state.zone_enter_ms is not None
            and state.last_dwell_ms is not None
            and ts_offset_ms - state.last_dwell_ms >= 30_000
        ):
            emit("ZONE_DWELL", zone, int(ts_offset_ms - state.zone_enter_ms))
            state.last_dwell_ms = ts_offset_ms

        if outbound and state.entered:
            if zone == state.zone and zone is not None and state.zone_enter_ms is not None:
                emit("ZONE_EXIT", zone, int(ts_offset_ms - state.zone_enter_ms))
            emit("EXIT")
            state.entered = False
            state.zone_enter_ms = None
            state.last_dwell_ms = None

        state.last_y = y
        state.last_ms = ts_offset_ms
        state.zone = zone
        return events

    def retain_tracks(self, active_ids: set[int]) -> None:
        """Expire missing tracks without manufacturing exits."""
        self._tracks = {
            track_id: state for track_id, state in self._tracks.items() if track_id in active_ids
        }

    def flush_exits(self, ts_offset_ms: float) -> list[dict]:
        """End the observation without fabricating exit events.

        Coverage-gap/session closure semantics belong to D11. New clips have
        independent local tracking state.
        """
        self._tracks.clear()
        return []
