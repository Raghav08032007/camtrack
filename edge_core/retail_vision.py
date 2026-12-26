"""Retail vision: visual shelf-gap detection. (Concealment / shoplifting detection is NOT_FEASIBLE in features.yaml.)"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np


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
