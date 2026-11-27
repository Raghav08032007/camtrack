"""Baseline-week anomaly detection (no Flask imports).

Compares recent hourly event counts against a 7-day baseline per hour-of-day
and flags unusual spikes (e.g. after-hours activity) or unexpected drops.
"""

from __future__ import annotations

from typing import Any

import numpy as np


def detect_baseline_anomalies(
    baseline_hourly: dict[int, list[float]],
    current_hourly: dict[int, float],
    quiet_hours: tuple[int, int] | None = None,
    z_threshold: float = 2.0,
) -> dict[str, Any]:
    """
    Compare current hour-of-day counts against baseline-week samples.

    Args:
        baseline_hourly: {hour (0..23): [day1_count, day2_count, ...]}
        current_hourly:  {hour (0..23): today_count}
        quiet_hours:     Optional (start_hour, end_hour) e.g. (22, 6)
        z_threshold:     Standard deviations above baseline mean to flag spike.
    """
    anomalies: list[dict[str, Any]] = []

    for hour, current_val in sorted(current_hourly.items()):
        samples = baseline_hourly.get(hour, [])
        mean = float(np.mean(samples)) if samples else 0.0
        std = float(np.std(samples)) if len(samples) >= 2 else max(1.0, mean * 0.25)
        effective_std = max(std, 1.0)
        z_score = (current_val - mean) / effective_std

        in_quiet = False
        if quiet_hours is not None:
            qs, qe = quiet_hours
            if qs <= qe:
                in_quiet = qs <= hour < qe
            else:
                in_quiet = hour >= qs or hour < qe

        if in_quiet and current_val > max(1.0, mean + 1.0):
            anomalies.append({
                "hour": hour,
                "type": "after_hours_spike",
                "severity": "high",
                "current": round(current_val, 1),
                "baseline_mean": round(mean, 1),
                "z_score": round(z_score, 2),
                "message": f"Unexpected activity ({int(current_val)} events) during quiet hour {hour:02d}:00.",
            })
        elif z_score >= z_threshold and current_val >= 3:
            anomalies.append({
                "hour": hour,
                "type": "activity_spike",
                "severity": "medium",
                "current": round(current_val, 1),
                "baseline_mean": round(mean, 1),
                "z_score": round(z_score, 2),
                "message": f"Activity spike at {hour:02d}:00 ({int(current_val)} vs baseline {mean:.1f}).",
            })

    return {
        "anomaly_count": len(anomalies),
        "status": "alert" if anomalies else "normal",
        "anomalies": anomalies,
    }
