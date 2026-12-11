"""Local person detector for the pinned OpenCV Zoo YOLOX-s ONNX checkpoint."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MODEL_SHA256 = "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"
MODEL_SIZE = 35_858_002


@dataclass(frozen=True)
class Detection:
    bbox: tuple[float, float, float, float]
    confidence: float


def verify_checkpoint(path: Path) -> None:
    if path.stat().st_size != MODEL_SIZE:
        raise ValueError("unexpected YOLOX checkpoint size")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != MODEL_SHA256:
            raise ValueError("YOLOX checkpoint checksum mismatch")


class PersonDetector:
    """CPU inference baseline, not a production accuracy guarantee."""

    def __init__(self, path: Path, threshold: float = 0.5):
        import cv2
        import numpy as np

        if not 0 < threshold < 1:
            raise ValueError("confidence threshold must be between zero and one")
        verify_checkpoint(path)
        self.threshold = threshold
        self.net = cv2.dnn.readNetFromONNX(str(path))
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        centers = []
        strides = []
        for step in (8, 16, 32):
            for y in range(640 // step):
                for x in range(640 // step):
                    centers.append((x, y))
                    strides.append(step)
        self.grid = np.asarray(centers, dtype=np.float32)
        self.stride = np.asarray(strides, dtype=np.float32)[:, None]

    def detect(self, frame: Any) -> list[Detection]:
        import cv2
        import numpy as np

        if frame.ndim != 3 or frame.shape[2] != 3:
            raise ValueError("expected BGR video frame")
        height, width = frame.shape[:2]
        if min(width, height) <= 0:
            raise ValueError("empty frame")
        scale = min(640 / width, 640 / height)
        new_width, new_height = max(1, int(width * scale)), max(1, int(height * scale))
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        padded = np.full((640, 640, 3), 114, dtype=np.float32)
        padded[:new_height, :new_width] = cv2.resize(rgb, (new_width, new_height))
        tensor = np.ascontiguousarray(padded.transpose(2, 0, 1)[None])
        self.net.setInput(tensor)
        raw = np.asarray(self.net.forward())
        if raw.shape != (1, 8400, 85) or not np.isfinite(raw).all():
            raise ValueError("unexpected YOLOX raw output")
        pred = raw[0]
        scores = pred[:, 4] * pred[:, 5]
        valid = np.flatnonzero(
            (scores >= self.threshold) & (scores <= 1) & (np.argmax(pred[:, 5:], axis=1) == 0)
        )
        if not valid.size:
            return []
        xy = (pred[valid, :2] + self.grid[valid]) * self.stride[valid]
        wh = np.exp(np.clip(pred[valid, 2:4], -20, 20)) * self.stride[valid]
        boxes = np.concatenate((xy - wh / 2, wh), axis=1)
        keep = cv2.dnn.NMSBoxes(boxes.tolist(), scores[valid].tolist(), self.threshold, 0.45)
        detections = []
        for index in np.asarray(keep).reshape(-1):
            x, y, w, h = boxes[int(index)] / scale
            clipped = (
                max(0.0, float(x)),
                max(0.0, float(y)),
                min(float(width), float(x + w)),
                min(float(height), float(y + h)),
            )
            if clipped[2] > clipped[0] and clipped[3] > clipped[1]:
                detections.append(Detection(clipped, float(scores[valid[int(index)]])))
        return detections
