"""Hospitality & Cloud-Kitchen SOP analytics: Rider Handover Wait-Time & Kitchen Hygiene."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np


def analyze_rider_handover(
    rider_wait_seconds: list[float],
    sla_seconds: float = 180.0,
) -> dict[str, Any]:
    """Compute delivery rider wait-time KPIs and SLA breaches."""
    if not rider_wait_seconds:  # no data is null, never "100% compliant"
        return {
            "rider_count": 0,
            "avg_wait_seconds": None,
            "max_wait_seconds": None,
            "sla_breaches": 0,
            "sla_compliance_pct": None,
            "status": "no_data",
        }

    avg_wait = sum(rider_wait_seconds) / len(rider_wait_seconds)
    max_wait = max(rider_wait_seconds)
    breaches = sum(1 for w in rider_wait_seconds if w > sla_seconds)
    compliance = ((len(rider_wait_seconds) - breaches) / len(rider_wait_seconds)) * 100.0

    return {
        "rider_count": len(rider_wait_seconds),
        "avg_wait_seconds": round(avg_wait, 1),
        "max_wait_seconds": round(max_wait, 1),
        "sla_breaches": breaches,
        "sla_compliance_pct": round(compliance, 1),
        "status": "alert" if breaches > 0 else "ok",
    }


def check_kitchen_hygiene(frame_bgr: np.ndarray) -> dict[str, Any]:
    """Picture measurements from one kitchen frame: brightness, share of blue pixels and edge density.

    These are not validated hygiene checks (any blue object raises the blue share, any busy texture
    raises edge density), so no hygiene score or pass/fail verdict is returned."""
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    brightness = float(hsv[:, :, 2].mean())

    # Blue/white hygienic cap or glove colour signature
    blue_mask = cv2.inRange(hsv, (90, 50, 50), (130, 255, 255))
    blue_ratio = float(np.count_nonzero(blue_mask)) / (frame_bgr.shape[0] * frame_bgr.shape[1])

    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 80, 180)
    clutter_ratio = float(np.count_nonzero(edges)) / (frame_bgr.shape[0] * frame_bgr.shape[1])

    return {
        "brightness": round(float(brightness), 1),
        "lighting_ok": bool(brightness >= 65.0),
        "blue_pixels_pct": round(blue_ratio * 100.0, 2),
        "edge_density_pct": round(clutter_ratio * 100.0, 2),
        "validated": False,
        "note": "Picture measurements only, not a hygiene verdict.",
    }
