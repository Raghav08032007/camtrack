"""Motion regions, zone geometry and frame annotation helpers (no model inference here; see edge-agent/detector.py)."""

from typing import Any, Optional
import cv2
import numpy as np


def detect_motion_regions(
    prev_frame: Optional[np.ndarray],
    curr_frame: np.ndarray,
    diff_threshold: int = 25,
    min_area_ratio: float = 0.004,
) -> list[dict[str, float]]:
    """Compare two BGR frames and return normalized bounding boxes [0..1] of motion regions."""
    if prev_frame is None or prev_frame.shape != curr_frame.shape:
        return []

    h, w = curr_frame.shape[:2]
    total_area = float(h * w)
    if total_area <= 0:
        return []

    g1 = cv2.GaussianBlur(cv2.cvtColor(prev_frame, cv2.COLOR_BGR2GRAY), (15, 15), 0)
    g2 = cv2.GaussianBlur(cv2.cvtColor(curr_frame, cv2.COLOR_BGR2GRAY), (15, 15), 0)
    delta = cv2.absdiff(g1, g2)
    _, thresh = cv2.threshold(delta, diff_threshold, 255, cv2.THRESH_BINARY)
    thresh = cv2.dilate(thresh, None, iterations=2)

    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes: list[dict[str, float]] = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area / total_area < min_area_ratio:
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        boxes.append(
            {
                "x": round(x / w, 4),
                "y": round(y / h, 4),
                "w": round(bw / w, 4),
                "h": round(bh / h, 4),
                "confidence": round(min(0.99, 0.60 + (area / total_area) * 2.5), 2),
            }
        )
    return boxes


def point_in_polygon(px: float, py: float, polygon: list[dict[str, float]]) -> bool:
    """Ray-casting point-in-polygon check for normalized [0..1] coordinates."""
    if len(polygon) < 3:
        return False
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]["x"], polygon[i]["y"]
        xj, yj = polygon[j]["x"], polygon[j]["y"]
        intersect = ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-9) + xi)
        if intersect:
            inside = not inside
        j = i
    return inside


def box_overlaps_zone(box: dict[str, float], zone_polygon: list[dict[str, float]]) -> bool:
    """Return True if the center or any corner of a normalized box falls inside zone_polygon."""
    cx = box["x"] + box["w"] / 2.0
    cy = box["y"] + box["h"] / 2.0
    points = [
        (cx, cy),
        (box["x"], box["y"]),
        (box["x"] + box["w"], box["y"]),
        (box["x"], box["y"] + box["h"]),
        (box["x"] + box["w"], box["y"] + box["h"]),
    ]
    return any(point_in_polygon(px, py, zone_polygon) for px, py in points)


def annotate_frame(
    frame: np.ndarray,
    boxes: list[dict[str, float]],
    zones: Optional[list[dict[str, Any]]] = None,
) -> np.ndarray:
    """Draw motion/detection bounding boxes and zone polygons onto a copy of frame."""
    out = frame.copy()
    h, w = out.shape[:2]

    if zones:
        for z in zones:
            pts = z.get("polygon") or []
            if len(pts) >= 3:
                poly = np.array([[int(p["x"] * w), int(p["y"] * h)] for p in pts], dtype=np.int32)
                cv2.polylines(out, [poly], isClosed=True, color=(255, 140, 0), thickness=2)
                label = z.get("name", "Zone")
                cv2.putText(out, label, tuple(poly[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 140, 0), 2)

    for b in boxes:
        x1 = int(b["x"] * w)
        y1 = int(b["y"] * h)
        x2 = int((b["x"] + b["w"]) * w)
        y2 = int((b["y"] + b["h"]) * h)
        cv2.rectangle(out, (x1, y1), (x2, y2), (16, 185, 129), 2)
        conf = b.get("confidence", 0.0)
        cv2.putText(out, f"motion {conf:.2f}", (x1, max(15, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (16, 185, 129), 2)

    return out
