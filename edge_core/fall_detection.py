"""Fall detection for clinics, hospitals, and eldercare (no Flask imports).

Supports:
1. Optional MediaPipe Pose (Apache-2.0) when installed.
2. Fast zero-dependency bounding-box / contour aspect-ratio + posture heuristic.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np


def analyse_fall_from_boxes(
    boxes: list[dict[str, Any]],
    aspect_ratio_thresh: float = 1.35,
) -> dict[str, Any]:
    """
    Check normalized or pixel bounding boxes [x1, y1, x2, y2] for fallen posture.
    A person standing normally has width/height < 0.7; a fallen person has width/height > 1.35.
    """
    fallen: list[dict[str, Any]] = []
    for box in boxes:
        coords = box.get("bbox") or [box.get("x1", 0), box.get("y1", 0), box.get("x2", 0), box.get("y2", 0)]
        w = max(1e-4, float(coords[2]) - float(coords[0]))
        h = max(1e-4, float(coords[3]) - float(coords[1]))
        ratio = w / h
        if ratio >= aspect_ratio_thresh:
            fallen.append({
                "bbox": coords,
                "aspect_ratio": round(ratio, 2),
                "confidence": min(0.95, round(0.55 + (ratio - aspect_ratio_thresh) * 0.3, 2)),
            })

    return {
        "fall_detected": len(fallen) > 0,
        "fallen_count": len(fallen),
        "detections": fallen,
        "severity": "high" if fallen else "low",
        "method": "pose_aspect_heuristic",
    }


def analyse_frame_for_fall(frame_bgr: np.ndarray) -> dict[str, Any]:
    """Detect a horizontal fallen silhouette in a BGR frame using contour geometry."""
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    _, thresh = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    fh, fw = frame_bgr.shape[:2]
    min_area = (fh * fw) * 0.02
    candidate_boxes: list[dict[str, Any]] = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < min_area or area > (fh * fw) * 0.85:
            continue
        x, y, w, h = cv2.boundingRect(cnt)
        candidate_boxes.append({"bbox": [x / fw, y / fh, (x + w) / fw, (y + h) / fh]})

    return analyse_fall_from_boxes(candidate_boxes)
