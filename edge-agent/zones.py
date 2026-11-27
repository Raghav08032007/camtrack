"""Zone geometry (point-in-polygon, line crossing) and schedule evaluation."""

from datetime import datetime
from typing import Any


def point_in_polygon(px: float, py: float, polygon: list[dict[str, float]]) -> bool:
    """Ray-casting point-in-polygon check for normalized [0..1] coordinates."""
    if len(polygon) < 3:
        return False
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = float(polygon[i]["x"]), float(polygon[i]["y"])
        xj, yj = float(polygon[j]["x"]), float(polygon[j]["y"])
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-9) + xi):
            inside = not inside
        j = i
    return inside


def _ccw(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> bool:
    return (c[1] - a[1]) * (b[0] - a[0]) > (b[1] - a[1]) * (c[0] - a[0])


def segments_intersect(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    d: tuple[float, float],
) -> bool:
    """Return True if line segment AB intersects line segment CD."""
    return _ccw(a, c, d) != _ccw(b, c, d) and _ccw(a, b, c) != _ccw(a, b, d)


def crossed_line(
    prev_pt: tuple[float, float] | None,
    curr_pt: tuple[float, float],
    line_points: list[dict[str, float]],
) -> bool:
    """Return True if movement from prev_pt to curr_pt crosses the first segment of line_points."""
    if prev_pt is None or len(line_points) < 2:
        return False
    p1 = (float(line_points[0]["x"]), float(line_points[0]["y"]))
    p2 = (float(line_points[1]["x"]), float(line_points[1]["y"]))
    return segments_intersect(prev_pt, curr_pt, p1, p2)


def is_within_schedule(schedule: dict[str, Any], now: datetime | None = None) -> bool:
    """Check whether current hour falls inside the zone's active schedule."""
    if not schedule or schedule.get("always", True):
        return True
    dt = now or datetime.now()
    start_h = int(schedule.get("start_hour", 0))
    end_h = int(schedule.get("end_hour", 24))
    h = dt.hour
    if start_h <= end_h:
        return start_h <= h < end_h
    return h >= start_h or h < end_h
