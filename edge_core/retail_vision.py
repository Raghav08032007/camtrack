"""Retail vision analytics: Shoplifting Concealment Heuristic (Veesion parity) & Visual Shelf-Gap Detection."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np


def detect_concealment_gesture(
    pose_sequence: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Evaluate a sequence of person+hand/bag observations for shoplifting concealment:
    - Hand/item moves rapidly toward torso/bag/pocket (distance <= 0.08 normalized)
      after extending toward shelf (distance >= 0.18).
    Zero facial recognition; purely anonymized motion geometry.
    """
    if len(pose_sequence) < 2:
        return {
            "concealment_detected": False,
            "confidence": 0.0,
            "reason": "Need at least 2 sequential frames.",
        }

    distances = []
    for step in pose_sequence:
        hx, hy = float(step.get("hand_x", 0.5)), float(step.get("hand_y", 0.5))
        bx, by = float(step.get("bag_or_pocket_x", 0.5)), float(step.get("bag_or_pocket_y", 0.5))
        dist = float(np.hypot(hx - bx, hy - by))
        distances.append(dist)

    reached_out = max(distances[:-1]) >= 0.16
    tucked_in = min(distances[1:]) <= 0.08
    rapid_drop = (max(distances) - min(distances)) >= 0.12

    detected = reached_out and tucked_in and rapid_drop
    conf = min(0.94, round(0.55 + (max(distances) - min(distances)) * 1.4, 2)) if detected else 0.15

    return {
        "concealment_detected": detected,
        "confidence": conf,
        "max_reach_dist": round(max(distances), 3),
        "min_tuck_dist": round(min(distances), 3),
        "severity": "high" if detected else "low",
        "reason": "Reach-to-pocket/bag concealment motion detected." if detected else "Normal browsing motion.",
    }


def detect_shelf_gaps(
    frame_bgr: np.ndarray,
    rows: int = 2,
    cols: int = 4,
    edge_threshold: float = 0.035,
) -> dict[str, Any]:
    """
    Divide a retail shelf image into a rows x cols grid and detect empty slots
    where texture/edge density is below `edge_threshold`.
    """
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 60, 150)
    h, w = edges.shape

    empty_slots: list[dict[str, Any]] = []
    total_slots = rows * cols
    for r in range(rows):
        for c in range(cols):
            y0, y1 = r * h // rows, (r + 1) * h // rows
            x0, x1 = c * w // cols, (c + 1) * w // cols
            cell = edges[y0:y1, x0:x1]
            density = float(np.count_nonzero(cell)) / max(1, cell.size)
            if density < edge_threshold:
                empty_slots.append({"row": r, "col": c, "edge_density": round(density, 4)})

    empty_pct = round((len(empty_slots) / total_slots) * 100.0, 1)
    return {
        "total_slots": total_slots,
        "empty_slots_count": len(empty_slots),
        "empty_slots_pct": empty_pct,
        "restock_needed": empty_pct >= 25.0,
        "empty_slots": empty_slots,
    }
