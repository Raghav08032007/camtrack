"""Safety, PPE high-visibility vest/helmet check, and fall posture heuristic (no Flask imports)."""

from typing import Any
import cv2
import numpy as np


def evaluate_safety_ppe(frame: np.ndarray, min_hivis_ratio: float = 0.015) -> dict[str, Any]:
    """Check for high-visibility PPE (yellow/green/orange) in HSV space."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    # High-vis yellow-green & safety orange HSV masks
    mask_yellow = cv2.inRange(hsv, np.array([18, 90, 90]), np.array([40, 255, 255]))
    mask_orange = cv2.inRange(hsv, np.array([5, 120, 110]), np.array([17, 255, 255]))
    combined = cv2.bitwise_or(mask_yellow, mask_orange)

    total_pixels = float(frame.shape[0] * frame.shape[1]) or 1.0
    hivis_ratio = float(cv2.countNonZero(combined)) / total_pixels
    ppe_detected = hivis_ratio >= min_hivis_ratio

    annotated = frame.copy()
    if ppe_detected:
        contours, _ = cv2.findContours(combined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in contours:
            if cv2.contourArea(cnt) > 150:
                x, y, w, h = cv2.boundingRect(cnt)
                cv2.rectangle(annotated, (x, y), (x + w, y + h), (16, 185, 129), 2)
        cv2.putText(annotated, "PPE OK", (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (16, 185, 129), 2)
    else:
        cv2.putText(annotated, "PPE MISSING", (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 60, 255), 2)

    return {
        "ppe_detected": ppe_detected,
        "hivis_coverage_pct": round(hivis_ratio * 100, 2),
        "annotated_frame": annotated,
    }
