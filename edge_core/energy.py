"""Energy-saving analyser: detects lights/AC left on in empty zones (no Flask imports)."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np


def analyze_energy_waste(
    frame_bgr: np.ndarray,
    people_count: int = 0,
    brightness_threshold: float = 115.0,
    rate_per_kwh_rupees: float = 8.5,
    estimated_kw: float = 1.2,
    hours_idle: float = 1.0,
) -> dict[str, Any]:
    """
    Flag potential energy waste when a zone has bright lighting (mean V >= threshold)
    while `people_count == 0`.
    """
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    mean_brightness = float(hsv[:, :, 2].mean())
    lights_on = mean_brightness >= brightness_threshold
    waste_detected = lights_on and people_count == 0

    est_kwh = round(estimated_kw * hours_idle, 2) if waste_detected else 0.0
    est_rupees = round(est_kwh * rate_per_kwh_rupees, 2)

    return {
        "lights_on": lights_on,
        "people_count": people_count,
        "mean_brightness": round(mean_brightness, 1),
        "energy_waste_detected": waste_detected,
        "estimated_wasted_kwh": est_kwh,
        "estimated_wasted_rupees": est_rupees,
        "recommendation": (
            f"Turn off lights/AC in empty zone to save ~₹{est_rupees}/hr."
            if waste_detected
            else "No energy waste detected."
        ),
    }
