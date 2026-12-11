"""Conservative consecutive-frame IoU association baseline.

Missing observations expire immediately; no appearance-based re-identification.
This is not ByteTrack and does not claim robustness to occlusion.
"""

from __future__ import annotations

from packages.vision.src.vision.detector import Detection


def intersection_over_union(a: Detection, b: Detection) -> float:
    x1, y1, x2, y2 = a.bbox
    u1, v1, u2, v2 = b.bbox
    shared = max(0.0, min(x2, u2) - max(x1, u1)) * max(0.0, min(y2, v2) - max(y1, v1))
    union = (x2 - x1) * (y2 - y1) + (u2 - u1) * (v2 - v1) - shared
    return shared / union if union > 0 else 0.0


class ConsecutiveAssociation:
    def __init__(self, threshold: float = 0.25):
        if not 0 < threshold <= 1:
            raise ValueError("invalid association threshold")
        self.threshold = threshold
        self.previous: dict[int, Detection] = {}
        self.next_id = 1

    def update(self, detections: list[Detection]) -> dict[int, Detection]:
        candidates = sorted(
            (
                (intersection_over_union(old, new), track_id, index)
                for track_id, old in self.previous.items()
                for index, new in enumerate(detections)
            ),
            reverse=True,
        )
        current: dict[int, Detection] = {}
        used: set[int] = set()
        for score, track_id, index in candidates:
            if score < self.threshold:
                break
            if track_id not in current and index not in used:
                current[track_id] = detections[index]
                used.add(index)
        for index, detection in enumerate(detections):
            if index not in used:
                current[self.next_id] = detection
                self.next_id += 1
        self.previous = current
        return current
