"""ByteTrack-style two-stage multi-object tracker (MIT-compatible, pure NumPy, no C++ build).

Key ByteTrack principle:
1. Split detections into high-confidence (>= high_thresh) and low-confidence (< high_thresh).
2. Predict track positions via simple linear velocity (constant-velocity model).
3. Stage 1: Match active tracks to high-confidence detections via IoU.
4. Stage 2: Match remaining unmatched tracks to low-confidence detections (recovers occluded objects).
5. Keep lost tracks for `track_buffer` frames before retiring.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np


def _iou(box_a: list[float], box_b: list[float]) -> float:
    x1 = max(box_a[0], box_b[0])
    y1 = max(box_a[1], box_b[1])
    x2 = min(box_a[2], box_b[2])
    y2 = min(box_a[3], box_b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, box_a[2] - box_a[0]) * max(0.0, box_a[3] - box_a[1])
    area_b = max(0.0, box_b[2] - box_b[0]) * max(0.0, box_b[3] - box_b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


def _centroid(bbox: list[float]) -> tuple[float, float]:
    return ((bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0)


@dataclass
class _Track:
    track_id: int
    bbox: list[float]
    confidence: float
    label: str
    velocity: tuple[float, float] = (0.0, 0.0)
    age: int = 0
    lost_frames: int = 0
    prev_centroid: Optional[tuple[float, float]] = None

    def predict(self) -> list[float]:
        dx, dy = self.velocity
        return [
            self.bbox[0] + dx,
            self.bbox[1] + dy,
            self.bbox[2] + dx,
            self.bbox[3] + dy,
        ]

    def update(self, new_bbox: list[float], confidence: float) -> None:
        old_c = _centroid(self.bbox)
        new_c = _centroid(new_bbox)
        self.prev_centroid = old_c
        # Exponential moving average of velocity
        vx = 0.6 * (new_c[0] - old_c[0]) + 0.4 * self.velocity[0]
        vy = 0.6 * (new_c[1] - old_c[1]) + 0.4 * self.velocity[1]
        self.velocity = (vx, vy)
        self.bbox = list(new_bbox)
        self.confidence = confidence
        self.lost_frames = 0
        self.age += 1


class ByteTracker:
    """Two-stage IoU ByteTrack tracker for crowded retail/restaurant scenes."""

    def __init__(
        self,
        high_thresh: float = 0.5,
        low_thresh: float = 0.15,
        iou_thresh: float = 0.25,
        track_buffer: int = 15,
    ) -> None:
        self.high_thresh = high_thresh
        self.low_thresh = low_thresh
        self.iou_thresh = iou_thresh
        self.track_buffer = track_buffer
        self.next_id = 1
        self.tracks: dict[int, _Track] = {}

    def _greedy_match(
        self, track_ids: list[int], dets: list[dict]
    ) -> tuple[list[tuple[int, int]], list[int], list[int]]:
        if not track_ids or not dets:
            return [], list(track_ids), list(range(len(dets)))

        iou_matrix = np.zeros((len(track_ids), len(dets)), dtype=np.float32)
        for ti, tid in enumerate(track_ids):
            pred_box = self.tracks[tid].predict()
            for di, det in enumerate(dets):
                iou_matrix[ti, di] = _iou(pred_box, det["bbox"])

        matched: list[tuple[int, int]] = []
        used_t: set[int] = set()
        used_d: set[int] = set()

        # Greedy highest-IoU assignment
        while True:
            idx = int(np.argmax(iou_matrix))
            ti, di = divmod(idx, len(dets))
            best_iou = float(iou_matrix[ti, di])
            if best_iou < self.iou_thresh:
                break
            matched.append((track_ids[ti], di))
            used_t.add(ti)
            used_d.add(di)
            iou_matrix[ti, :] = -1.0
            iou_matrix[:, di] = -1.0

        unmatched_t = [track_ids[i] for i in range(len(track_ids)) if i not in used_t]
        unmatched_d = [i for i in range(len(dets)) if i not in used_d]
        return matched, unmatched_t, unmatched_d

    def update(self, detections: list[dict]) -> list[dict]:
        """Update tracks with current frame detections and return enriched active detections."""
        high_dets = [d for d in detections if float(d.get("confidence", 1.0)) >= self.high_thresh]
        low_dets = [
            d for d in detections
            if self.low_thresh <= float(d.get("confidence", 1.0)) < self.high_thresh
        ]

        active_ids = list(self.tracks.keys())
        matched_hi, unmatched_t, unmatched_hi_d = self._greedy_match(active_ids, high_dets)

        enriched: list[dict] = []
        for tid, di in matched_hi:
            det = high_dets[di]
            tr = self.tracks[tid]
            tr.update(det["bbox"], float(det.get("confidence", 1.0)))
            enriched.append({
                **det,
                "track_id": tid,
                "centroid": _centroid(det["bbox"]),
                "prev_centroid": tr.prev_centroid,
            })

        # Stage 2: match remaining tracks against low-confidence detections (occlusion recovery)
        matched_lo, still_unmatched_t, _ = self._greedy_match(unmatched_t, low_dets)
        for tid, di in matched_lo:
            det = low_dets[di]
            tr = self.tracks[tid]
            tr.update(det["bbox"], float(det.get("confidence", 0.3)))
            enriched.append({
                **det,
                "track_id": tid,
                "centroid": _centroid(det["bbox"]),
                "prev_centroid": tr.prev_centroid,
            })

        # Increment lost frames and prune expired tracks
        for tid in still_unmatched_t:
            self.tracks[tid].lost_frames += 1
            if self.tracks[tid].lost_frames > self.track_buffer:
                del self.tracks[tid]

        # Spawn new tracks for unmatched high-confidence detections
        for di in unmatched_hi_d:
            det = high_dets[di]
            tid = self.next_id
            self.next_id += 1
            self.tracks[tid] = _Track(
                track_id=tid,
                bbox=list(det["bbox"]),
                confidence=float(det.get("confidence", 1.0)),
                label=str(det.get("label", "person")),
            )
            enriched.append({
                **det,
                "track_id": tid,
                "centroid": _centroid(det["bbox"]),
                "prev_centroid": None,
            })

        return enriched
