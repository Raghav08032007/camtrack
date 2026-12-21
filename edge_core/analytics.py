"""Queue counting, footfall, and walk-away loss estimation (no Flask imports)."""

from typing import Any, Optional
import numpy as np

from edge_core.motion import annotate_frame, box_overlaps_zone, detect_motion_regions


def analyze_queue_and_walkaways(
    frames: list[np.ndarray],
    queue_polygon: Optional[list[dict[str, float]]] = None,
    avg_ticket_rupees: float | None = None,
) -> dict[str, Any]:
    """Analyze a sequence of frames to count queue length, walk-aways, and estimated lost sales."""
    if len(frames) < 2:
        raise ValueError("At least 2 frames are required for queue analysis")

    base = frames[0]
    counts: list[int] = []
    last_boxes: list[dict[str, float]] = []

    for idx in range(1, len(frames)):
        boxes = detect_motion_regions(base, frames[idx], diff_threshold=20, min_area_ratio=0.003)
        if queue_polygon and len(queue_polygon) >= 3:
            in_queue = [b for b in boxes if box_overlaps_zone(b, queue_polygon)]
        else:
            in_queue = boxes
        counts.append(len(in_queue))
        last_boxes = in_queue

    peak_queue = max(counts) if counts else 0
    current_queue = counts[-1] if counts else 0
    walkaway_count = max(0, peak_queue - current_queue) if peak_queue >= 2 else 0
    # Money is only estimated when the owner supplies their own average ticket value.
    estimated_lost_rupees = round(walkaway_count * avg_ticket_rupees, 2) if avg_ticket_rupees is not None else None

    zones_to_draw = (
        [{"name": "Queue Zone", "polygon": queue_polygon}]
        if queue_polygon and len(queue_polygon) >= 3
        else None
    )
    annotated = annotate_frame(frames[-1], last_boxes, zones=zones_to_draw)

    return {
        "peak_queue": peak_queue,
        "current_queue": current_queue,
        "walkaway_count": walkaway_count,
        "estimated_lost_rupees": estimated_lost_rupees,
        "boxes": last_boxes,
        "annotated_frame": annotated,
    }


