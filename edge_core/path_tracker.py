"""Multi-camera anonymized path tracking across a site (Spot AI / Ambient.ai parity)."""

from __future__ import annotations

from collections import Counter
from typing import Any


def build_anonymized_visitor_paths(
    events: list[dict[str, Any]],
    max_gap_seconds: int = 300,
) -> dict[str, Any]:
    """
    Group sequential camera transitions within `max_gap_seconds` into anonymized paths
    (e.g. 'Main Gate -> Aisle 2 -> Billing Counter') without storing any biometric IDs.
    """
    ordered = sorted(events, key=lambda e: str(e.get("occurred_at") or ""))
    if not ordered:
        return {"paths_count": 0, "top_transitions": [], "sample_paths": []}

    paths: list[list[str]] = []
    current_path: list[str] = []
    prev_ts = None

    for ev in ordered:
        cam_name = str(ev.get("camera_name") or f"Cam#{ev.get('camera_id')}")
        ts = ev.get("occurred_dt")
        if prev_ts is not None and ts is not None:
            gap = (ts - prev_ts).total_seconds()
            if gap > max_gap_seconds and current_path:
                paths.append(current_path)
                current_path = []
        if not current_path or current_path[-1] != cam_name:
            current_path.append(cam_name)
        prev_ts = ts

    if current_path:
        paths.append(current_path)

    transitions: Counter[str] = Counter()
    for p in paths:
        for i in range(len(p) - 1):
            transitions[f"{p[i]} -> {p[i + 1]}"] += 1

    return {
        "paths_count": len(paths),
        "top_transitions": [
            {"transition": k, "count": v} for k, v in transitions.most_common(5)
        ],
        "sample_paths": [" -> ".join(p) for p in paths[:5]],
    }
