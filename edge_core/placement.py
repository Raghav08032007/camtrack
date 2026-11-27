"""Camera Placement & Angle Coach: scores resolution, brightness, glare, and sharpness (no Flask imports)."""

from typing import Any
import cv2
import numpy as np

from edge_core.health import compute_blur_variance, compute_brightness


def analyze_camera_placement(frame: np.ndarray) -> dict[str, Any]:
    """Evaluate a camera frame for mounting, lighting, glare, and sharpness."""
    h, w = frame.shape[:2]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame

    brightness = round(compute_brightness(frame), 1)
    sharpness = round(compute_blur_variance(frame), 1)
    glare_pct = round((float(np.count_nonzero(gray >= 245)) / float(gray.size or 1)) * 100.0, 1)

    score = 100
    advice: list[str] = []

    if w < 640 or h < 480:
        score -= 20
        advice.append(f"Low resolution ({w}x{h}): raise stream to at least 720p for accurate zone/PPE detection.")

    if brightness < 35.0:
        score -= 30
        advice.append(f"Scene too dark (brightness {brightness}): add lighting or enable camera IR night mode.")

    if glare_pct > 18.0:
        score -= 25
        advice.append(f"High glare/backlight ({glare_pct}% blown-out pixels): tilt camera 10-15 degrees downward.")

    if sharpness < 50.0:
        score -= 25
        advice.append(f"Soft/blurred focus (sharpness {sharpness}): clean lens cover or adjust focus.")

    score = max(0, min(100, score))
    verdict = "EXCELLENT" if score >= 85 else ("FAIR" if score >= 60 else "NEEDS_ADJUSTMENT")
    if not advice:
        advice.append("Camera placement, lighting, and focus are optimal.")

    return {
        "placement_score": score,
        "verdict": verdict,
        "metrics": {
            "resolution": f"{w}x{h}",
            "brightness": brightness,
            "glare_pct": glare_pct,
            "sharpness": sharpness,
        },
        "advice": advice,
    }
