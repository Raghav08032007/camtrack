"""Phase 2 Real-Video Evaluation Harness.

Reads clips from tests/real_video/manifest.json, runs OnnxDetector + ByteTracker +
AnalyzerPipeline on real decoded frames, compares against manual ground_truth counts
when provided, and outputs docs/phase2_metrics.json. Never fabricates metrics.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2

ROOT = Path(__file__).resolve().parents[1]
EDGE_DIR = ROOT / "edge-agent"
for p in (str(ROOT), str(EDGE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from analyzers import AnalyzerPipeline  # noqa: E402
from detector import OnnxDetector  # noqa: E402
from tracker import ByteTracker  # noqa: E402


DEFAULT_ZONES = [
    {"id": 1, "type": "line", "name": "Door Line", "polygon_json": [{"x": 0.5, "y": 0.0}, {"x": 0.5, "y": 1.0}]},
    {"id": 2, "type": "intrusion", "name": "Entry Zone", "polygon_json": [{"x": 0.0, "y": 0.0}, {"x": 0.5, "y": 0.0}, {"x": 0.5, "y": 1.0}, {"x": 0.0, "y": 1.0}], "schedule_json": {"always": True}},
    {"id": 3, "type": "dwell", "name": "Waiting Area", "polygon_json": [{"x": 0.2, "y": 0.2}, {"x": 0.8, "y": 0.2}, {"x": 0.8, "y": 0.8}, {"x": 0.2, "y": 0.8}]},
    {"id": 4, "type": "counter", "name": "Counter", "polygon_json": [{"x": 0.7, "y": 0.0}, {"x": 1.0, "y": 0.0}, {"x": 1.0, "y": 1.0}, {"x": 0.7, "y": 1.0}]},
]


def evaluate_manifest(manifest_path: Path | None = None, model_name: str = "yolox_nano.onnx") -> dict[str, Any]:
    m_path = manifest_path or (ROOT / "tests" / "real_video" / "manifest.json")
    manifest = json.loads(m_path.read_text(encoding="utf-8"))
    model_path = EDGE_DIR / "models" / model_name
    if not model_path.exists():
        raise FileNotFoundError(f"Model not found: {model_path}")

    detector = OnnxDetector(str(model_path), conf_threshold=0.35)
    clip_results: list[dict[str, Any]] = []

    for clip in manifest.get("clips", []):
        video_path = ROOT / clip["file"]
        if not video_path.exists():
            clip_results.append({"id": clip["id"], "file": clip["file"], "status": "missing_file"})
            continue

        tracker = ByteTracker()
        pipeline = AnalyzerPipeline(cooldown_seconds=0.0)
        cap = cv2.VideoCapture(str(video_path))
        frames_decoded = 0
        person_dets = 0
        vehicle_dets = 0
        unique_tracks: set[int] = set()
        events_by_type: dict[str, int] = {}
        in_count = 0
        out_count = 0
        t0 = time.perf_counter()

        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                dets = detector.detect(frame)
                for d in dets:
                    if d["label"] == "person":
                        person_dets += 1
                    else:
                        vehicle_dets += 1
                tracks = tracker.update(dets)
                for t in tracks:
                    unique_tracks.add(int(t["track_id"]))
                emitted = pipeline.run(frame, dets, tracks, DEFAULT_ZONES, now=float(frames_decoded) * 0.2)
                for ev in emitted:
                    etype = ev["event_type"]
                    events_by_type[etype] = events_by_type.get(etype, 0) + 1
                    if etype == "line_cross":
                        if (ev.get("meta") or {}).get("direction") == "in":
                            in_count += 1
                        else:
                            out_count += 1
                frames_decoded += 1
        finally:
            cap.release()

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        gt = clip.get("ground_truth")
        if isinstance(gt, dict) and ("in_count" in gt or "out_count" in gt):
            gt_in = int(gt.get("in_count", 0))
            gt_out = int(gt.get("out_count", 0))
            counting_error = abs(in_count - gt_in) + abs(out_count - gt_out)
            gt_status = "evaluated"
        else:
            counting_error = None
            gt_status = "awaiting_ground_truth_labels"

        clip_results.append(
            {
                "id": clip["id"],
                "file": clip["file"],
                "licence": clip.get("licence"),
                "frames_decoded": frames_decoded,
                "elapsed_ms": round(elapsed_ms, 2),
                "person_detections": person_dets,
                "vehicle_detections": vehicle_dets,
                "unique_tracks": len(unique_tracks),
                "in_count": in_count,
                "out_count": out_count,
                "events_by_type": events_by_type,
                "counting_error": counting_error,
                "precision": None,
                "recall": None,
                "false_alerts_per_camera_per_day": None,
                "ground_truth_status": gt_status,
            }
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": model_name,
        "clips": clip_results,
    }


def main() -> None:
    report = evaluate_manifest()
    out_path = ROOT / "docs" / "phase2_metrics.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
