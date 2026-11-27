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
    if not rider_wait_seconds:
        return {
            "rider_count": 0,
            "avg_wait_seconds": 0.0,
            "max_wait_seconds": 0.0,
            "sla_breaches": 0,
            "sla_compliance_pct": 100.0,
            "status": "ok",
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
    """
    Evaluate kitchen hygiene indicators from a frame:
    - Brightness/lighting adequacy
    - Cleanliness / clutter edge-density proxy
    - Blue/white glove & cap colour-band presence proxy
    """
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    brightness = float(hsv[:, :, 2].mean())

    # Blue/white hygienic cap or glove colour signature
    blue_mask = cv2.inRange(hsv, (90, 50, 50), (130, 255, 255))
    blue_ratio = float(np.count_nonzero(blue_mask)) / (frame_bgr.shape[0] * frame_bgr.shape[1])

    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 80, 180)
    clutter_ratio = float(np.count_nonzero(edges)) / (frame_bgr.shape[0] * frame_bgr.shape[1])

    lighting_ok = brightness >= 65.0
    hygiene_gear_visible = blue_ratio >= 0.015
    counter_clean = clutter_ratio < 0.22

    score = 40
    if lighting_ok:
        score += 20
    if hygiene_gear_visible:
        score += 20
    if counter_clean:
        score += 20

    return {
        "hygiene_score": score,
        "lighting_ok": lighting_ok,
        "hygiene_gear_visible": hygiene_gear_visible,
        "counter_clean": counter_clean,
        "verdict": "pass" if score >= 80 else "review_needed",
    }
