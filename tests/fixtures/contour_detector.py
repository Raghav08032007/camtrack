"""Contour-blob test detector for pipeline tests ONLY.

It labels every large contour as "person" with a made-up confidence, so it must
never run in production. It used to live in edge-agent/detector.py; Phase 0 moved
it here.
"""

from typing import Any, Optional

import cv2
import numpy as np


class MockDetector:
    """Deterministic contour-based person detector for pipeline testing without weights."""

    def __init__(self, motion_mask: Optional[np.ndarray] = None, min_area_ratio: float = 0.004) -> None:
        self.motion_mask = motion_mask
        self.min_area_ratio = min_area_ratio

    def detect(self, frame: np.ndarray, motion_mask: Optional[np.ndarray] = None) -> list[dict[str, Any]]:
        h, w = frame.shape[:2]
        total = float(h * w) or 1.0
        mask = motion_mask if motion_mask is not None else self.motion_mask

        if mask is None:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            edges = cv2.Canny(gray, 50, 150)
            mask = cv2.dilate(edges, None, iterations=2)

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        results: list[dict[str, Any]] = []
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area / total < self.min_area_ratio:
                continue
            x, y, bw, bh = cv2.boundingRect(cnt)
            results.append(
                {
                    "label": "person",
                    "confidence": round(min(0.99, 0.65 + (area / total) * 2.0), 2),
                    "bbox": [
                        round(x / w, 4),
                        round(y / h, 4),
                        round((x + bw) / w, 4),
                        round((y + bh) / h, 4),
                    ],
                }
            )
        return results

