"""Run CamTrack's own detector, tracker and analyzers over recorded clips, the way the edge agent does live.

Same model file and confidence threshold as the agent config, the same 5-per-second sampling on a fixed schedule,
the camera's own zones (copied into the manifest when the clip was recorded), and the clip's real recording time
as the analyzers' clock, so cooldowns, dwell times and after-hours schedules behave as they would have live.

    python scripts/phase2/predict_clips.py            # every clip without predictions
    python scripts/phase2/predict_clips.py --clip ID --force
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import cv2
import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "edge-agent"))
from edge_core.accuracy import percentile  # noqa: E402
from edge_core.bytetrack import ByteTracker  # noqa: E402
from scripts.phase2.evalstore import EvalStore  # noqa: E402

PREDICTION_SCHEMA = 1


def _analyzer_pipeline(entry: dict[str, Any], cooldown: float):
    from analyzers import AnalyzerPipeline  # edge-agent module
    return AnalyzerPipeline(site_config=entry.get("analyzer_config"),
                            enable_experimental=entry.get("experimental_analyzers"), cooldown_seconds=cooldown)


def pick_label_frames(sampled: int, event_frames: list[int], limit: int) -> list[int]:
    """Evenly spaced frames across the clip, plus every frame where an event fired (capped at `limit`)."""
    if sampled <= 0 or limit <= 0:
        return []
    step = max(1, sampled // limit)
    chosen = set(range(0, sampled, step)) if sampled > limit else set(range(sampled))
    chosen = set(sorted(chosen)[:limit])
    chosen.update(f for f in event_frames if 0 <= f < sampled)
    return sorted(chosen)


def predict_clip(store: EvalStore, entry: dict[str, Any], detector: Any, *, model_info: dict[str, Any],
                 sample_fps: float = 5.0, cooldown: float = 30.0, frame_width: int = 960,
                 label_limit: int = 30) -> dict[str, Any]:
    cap = cv2.VideoCapture(str(store.root / entry["file"]))
    if not cap.isOpened():
        raise RuntimeError(f"cannot open {entry['file']}")
    fps = cap.get(cv2.CAP_PROP_FPS) or float(entry.get("fps") or 0) or 15.0
    t0 = datetime.fromisoformat(entry["recorded_at"]).timestamp()
    tracker, pipeline = ByteTracker(), _analyzer_pipeline(entry, cooldown)
    zones = entry.get("zones") or []
    interval, next_due, raw = 1.0 / sample_fps, 0.0, -1
    frames: dict[str, Any] = {}
    events: list[dict[str, Any]] = []
    detect_ms: list[float] = []
    people = 0
    frame_dir = store.frame_path(entry["id"], 0).parent
    frame_dir.mkdir(parents=True, exist_ok=True)
    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            raw += 1
            t = raw / fps
            if t + 1e-9 < next_due:
                continue
            next_due = max(next_due + interval, t - interval)  # the agent's fixed schedule
            s = len(frames)
            started = time.perf_counter()
            dets = detector.detect(frame)
            detect_ms.append((time.perf_counter() - started) * 1000.0)
            tracks = tracker.update(dets)
            for ev in pipeline.run(frame, dets, tracks, zones, now=t0 + t):
                events.append({"t": round(t, 3), "frame": s, "type": ev["event_type"], "severity": ev.get("severity"),
                               "zone_id": ev.get("zone_id"), "label": ev.get("label"),
                               "confidence": ev.get("confidence")})
            people += sum(1 for d in dets if d.get("label") == "person")
            frames[str(s)] = {"t": round(t, 3), "raw_index": raw,
                              "boxes": [{"label": d["label"], "conf": d.get("confidence"), "box": d["bbox"]} for d in dets]}
            h, w = frame.shape[:2]
            small = cv2.resize(frame, (frame_width, int(h * frame_width / w))) if w > frame_width else frame
            cv2.imwrite(str(store.frame_path(entry["id"], s)), small, [cv2.IMWRITE_JPEG_QUALITY, 85])
    finally:
        cap.release()
    counter = next((a for a in pipeline.analyzers if a.name == "in_out_counting"), None)
    counts = {str(z): dict(v) for z, v in (counter.counts_by_zone.items() if counter else [])}
    return {
        "schema": PREDICTION_SCHEMA, "clip_id": entry["id"], "made_at": datetime.now(timezone.utc).isoformat(),
        "model": model_info, "sample_fps": sample_fps, "cooldown_seconds": cooldown, "video_fps": round(fps, 3),
        "frames": frames, "events": events, "counts": counts,
        "model_people_per_frame": round(people / len(frames), 2) if frames else None,
        "latency": {"detect_ms": {"n": len(detect_ms), "p50": percentile(detect_ms, 50), "p95": percentile(detect_ms, 95)}},
        "label_frames": pick_label_frames(len(frames), [e["frame"] for e in events], label_limit),
    }


def load_detector(config_path: Path, model: Optional[str], conf: Optional[float]):
    from detector import OnnxDetector  # edge-agent module
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
    det = (cfg or {}).get("detector") or {}
    raw = Path(model or det.get("onnx_model_path") or "edge-agent/models/yolox_nano.onnx")
    options = [raw] if raw.is_absolute() else [config_path.parent / raw, REPO / raw, REPO / "edge-agent" / raw]
    path = next((o for o in options if o.exists()), None)
    if path is None:
        raise SystemExit(f"model file not found: {raw}")
    threshold = float(conf if conf is not None else det.get("confidence_threshold", 0.45))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    detector = OnnxDetector(model_path=str(path), conf_threshold=threshold, intra_op_threads=int(det.get("threads", 2)))
    return detector, {"file": path.name, "sha256_12": digest, "confidence_threshold": threshold}


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="edge-agent/config.yaml")
    ap.add_argument("--model", help="ONNX model (default: the agent config's)")
    ap.add_argument("--conf", type=float, help="confidence threshold (default: the agent config's)")
    ap.add_argument("--clip", action="append", help="clip id (repeat; default: all without predictions)")
    ap.add_argument("--force", action="store_true", help="redo clips that already have predictions")
    ap.add_argument("--sample-fps", type=float, default=5.0)
    ap.add_argument("--cooldown", type=float, default=30.0)
    ap.add_argument("--eval-dir", default=None)
    args = ap.parse_args(argv)

    store = EvalStore(args.eval_dir)
    clips = [store.clip(c) for c in args.clip] if args.clip else store.clips()
    todo = [c for c in clips if args.force or store.predictions(c["id"]) is None]
    if not todo:
        print("Nothing to do: every clip already has predictions (use --force to redo).")
        return 0
    detector, info = load_detector(Path(args.config), args.model, args.conf)
    for entry in todo:
        started = time.monotonic()
        pred = predict_clip(store, entry, detector, model_info=info, sample_fps=args.sample_fps, cooldown=args.cooldown)
        store.save_predictions(entry["id"], pred)
        lat = pred["latency"]["detect_ms"]
        print(f"{entry['id']}: {len(pred['frames'])} frames, {len(pred['events'])} events, counts {pred['counts'] or '-'}, "
              f"detector p50 {lat['p50']} ms / p95 {lat['p95']} ms, {time.monotonic() - started:.1f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
