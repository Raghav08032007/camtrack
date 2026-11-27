"""Multi-object trackers: CentroidTracker and ByteTracker (two-stage IoU)."""

import math
from typing import Optional

from edge_core.bytetrack import ByteTracker  # noqa: F401


class CentroidTracker:
    """Associates normalized bounding boxes across consecutive frames by nearest centroid."""

    def __init__(self, max_distance: float = 0.15) -> None:
        self.next_id = 1
        self.max_distance = max_distance
        self.objects: dict[int, tuple[float, float]] = {}
        self.prev_objects: dict[int, tuple[float, float]] = {}

    def update(self, detections: list[dict]) -> list[dict]:
        """Return detections enriched with `track_id`, `centroid`, and `prev_centroid`."""
        if not detections:
            self.prev_objects = dict(self.objects)
            self.objects.clear()
            return []

        centroids = [
            ((d["bbox"][0] + d["bbox"][2]) / 2.0, (d["bbox"][1] + d["bbox"][3]) / 2.0)
            for d in detections
        ]

        new_objects: dict[int, tuple[float, float]] = {}
        new_prev: dict[int, tuple[float, float]] = {}
        used_existing: set[int] = set()
        enriched: list[dict] = []

        for idx, c in enumerate(centroids):
            best_id: Optional[int] = None
            best_dist = self.max_distance
            for oid, old_c in self.objects.items():
                if oid in used_existing:
                    continue
                dist = math.hypot(c[0] - old_c[0], c[1] - old_c[1])
                if dist < best_dist:
                    best_dist = dist
                    best_id = oid

            if best_id is None:
                oid = self.next_id
                self.next_id += 1
                prev_c = None
            else:
                oid = best_id
                used_existing.add(oid)
                prev_c = self.objects[oid]

            new_objects[oid] = c
            if prev_c is not None:
                new_prev[oid] = prev_c

            enriched.append({**detections[idx], "track_id": oid, "centroid": c, "prev_centroid": prev_c})

        self.prev_objects = new_prev
        self.objects = new_objects
        return enriched
