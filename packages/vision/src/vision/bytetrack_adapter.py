"""ByteTrack association using the pinned, Apache-licensed trackers package."""

from __future__ import annotations

from math import isfinite

from packages.vision.src.vision.detector import Detection


class ByteTrackAssociation:
    def __init__(self, fps: float):
        import numpy as np
        import supervision as sv
        from trackers import ByteTrackTracker

        if not isfinite(fps) or fps <= 0:
            raise ValueError("positive finite frame rate required")
        self.np = np
        self.sv = sv
        self.tracker = ByteTrackTracker(
            frame_rate=fps,
            lost_track_buffer=30,
            track_activation_threshold=0.5,
            high_conf_det_threshold=0.5,
        )

    def update(self, detections: list[Detection]) -> dict[int, Detection]:
        rows = self.sv.Detections(
            xyxy=self.np.asarray([d.bbox for d in detections], dtype=self.np.float32).reshape(
                -1, 4
            ),
            confidence=self.np.asarray([d.confidence for d in detections], dtype=self.np.float32),
            class_id=self.np.zeros(len(detections), dtype=int),
        )
        tracked = self.tracker.update(rows)
        if tracked.tracker_id is None:
            return {}
        if tracked.confidence is None:
            raise ValueError("ByteTrack returned tracks without detection confidence")
        result = {}
        for index, track_id in enumerate(tracked.tracker_id):
            if track_id < 0:
                continue
            x1, y1, x2, y2 = (float(value) for value in tracked.xyxy[index])
            confidence = float(tracked.confidence[index])
            result[int(track_id)] = Detection((x1, y1, x2, y2), confidence)
        return result
