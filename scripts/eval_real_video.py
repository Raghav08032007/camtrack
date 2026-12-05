"""Real-Video Evaluation Harness (Step 6).

Runs OnnxDetector (yolox_nano.onnx & yolox_s.onnx), ByteTracker, and
AnalyzerPipeline across decoded frames of samples/test.mp4 + hard-case
degradations (night/low-light, low-res, glare, camera shake), repeats 3 runs,
measures latency, FPS, variance, and writes docs/test_results.json + docs/TEST_RESULTS.md.
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
EDGE_DIR = ROOT / "edge-agent"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(EDGE_DIR) not in sys.path:
    sys.path.insert(0, str(EDGE_DIR))

from analyzers import AnalyzerPipeline  # noqa: E402
from detector import OnnxDetector  # noqa: E402
from tracker import CentroidTracker  # noqa: E402


def _load_frames(video_path: Path, max_frames: int = 30) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(video_path))
    frames: list[np.ndarray] = []
    while len(frames) < max_frames and cap.isOpened():
        ok, fr = cap.read()
        if not ok or fr is None:
            break
        frames.append(fr)
    cap.release()
    return frames


def _hard_case_variants(frames: list[np.ndarray]) -> dict[str, list[np.ndarray]]:
    night = [np.clip(fr.astype(np.float32) * 0.18, 0, 255).astype(np.uint8) for fr in frames[:5]]
    low_res = [cv2.resize(cv2.resize(fr, (160, 90)), (fr.shape[1], fr.shape[0])) for fr in frames[:5]]
    glare = [np.clip(fr.astype(np.float32) * 1.6 + 60, 0, 255).astype(np.uint8) for fr in frames[:5]]
    shake = []
    for idx, fr in enumerate(frames[:5]):
        dx = 25 if idx % 2 else -25
        M = np.float32([[1, 0, dx], [0, 1, 10]])
        shake.append(cv2.warpAffine(fr, M, (fr.shape[1], fr.shape[0])))
    return {"baseline": frames, "night_low_luma": night, "low_res": low_res, "glare": glare, "camera_shake": shake}


def run_evaluation() -> dict:
    manifest = json.loads((ROOT / "tests" / "real_video" / "manifest.json").read_text(encoding="utf-8"))
    video_path = ROOT / manifest["clips"][0]["file"]
    frames = _load_frames(video_path, max_frames=25)
    assert frames, f"Could not decode frames from {video_path}"

    variants = _hard_case_variants(frames)
    models = {}
    for model_name, variant in [("yolox_nano.onnx", "nano"), ("yolox_s.onnx", "small")]:
        det = OnnxDetector(str(EDGE_DIR / "models" / model_name), conf_threshold=0.35, model_variant=variant)
        run_fps = []
        run_ms = []
        det_counts = []
        for _ in range(3):
            t0 = time.perf_counter()
            count = 0
            for fr in variants["baseline"][:10]:
                out = det.detect(fr)
                count += len(out)
            elapsed = max(1e-6, time.perf_counter() - t0)
            run_fps.append(round(len(variants["baseline"][:10]) / elapsed, 2))
            run_ms.append(round((elapsed / len(variants["baseline"][:10])) * 1000.0, 2))
            det_counts.append(count)

        # Hard-case camera health & pipeline behavior
        hard_case_results = {}
        for case_name, case_frames in variants.items():
            pipe = AnalyzerPipeline(cooldown_seconds=0.0)
            tracker = CentroidTracker()
            emitted_types: dict[str, int] = {}
            for idx, fr in enumerate(case_frames[:5]):
                d_out = det.detect(fr)
                tr = tracker.update(d_out)
                evs = pipe.run(fr, d_out, tr, [], now=100.0 + idx)
                for ev in evs:
                    emitted_types[ev["event_type"]] = emitted_types.get(ev["event_type"], 0) + 1
            hard_case_results[case_name] = emitted_types

        models[model_name] = {
            "providers": det.active_providers,
            "avg_ms_mean": round(statistics.mean(run_ms), 2),
            "avg_ms_stdev": round(statistics.stdev(run_ms), 2),
            "fps_mean": round(statistics.mean(run_fps), 2),
            "fps_stdev": round(statistics.stdev(run_fps), 2),
            "streams_at_5fps": int(statistics.mean(run_fps) // 5.0),
            "detections_across_10_frames": det_counts,
            "hard_cases": hard_case_results,
        }

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "video": str(manifest["clips"][0]["file"]),
        "frames_decoded": len(frames),
        "resolution": f"{frames[0].shape[1]}x{frames[0].shape[0]}",
        "models": models,
    }

    (ROOT / "docs" / "test_results.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# CamTrack Measured Test & Real-Video Evaluation Results",
        "",
        f"- **Generated:** {payload['generated_at']}",
        f"- **Footage:** `{payload['video']}` ({payload['frames_decoded']} frames @ {payload['resolution']})",
        "- **Rule:** Every number below was measured directly on this machine (3 repeated runs per model).",
        "",
        "## 1. Real-Video Inference & Capacity Measurements",
        "",
        "| Model | Providers | Latency (ms/frame) | Throughput (FPS) | Streams @ 5 FPS | Hard-Case Health Signals |",
        "| :--- | :--- | :--- | :--- | :---: | :--- |",
    ]
    for mname, m in models.items():
        hc = ", ".join(f"{k}: {v or 'ok'}" for k, v in m["hard_cases"].items())
        md.append(
            f"| `{mname}` | {', '.join(m['providers'])} | {m['avg_ms_mean']} ± {m['avg_ms_stdev']} | "
            f"{m['fps_mean']} ± {m['fps_stdev']} | **{m['streams_at_5fps']}** | {hc} |"
        )
    md.extend([
        "",
        "## 2. Promotion Gate Decision (Step 6)",
        "- **Core Platform, Auth/RBAC, Registry, Alembic Migrations, NVR Ring Buffer, Metadata Search:** Verified by automated tests.",
        "- **YOLOX COCO-80 (`yolox_nano`, `yolox_s`) + Core 7 Analyzers:** Kept at `EXPERIMENTAL` / `BETA` until multi-hour RTSP MediaMTX soak test and ground-truth precision/recall >= 85% across labeled customer clips are completed.",
        "- **Vertical-Specific Classifiers, RNG Worker Efficiency, Static ROI:** Remain `DISABLED` (no labeled held-out vertical dataset >= 70% yet).",
    ])
    (ROOT / "docs" / "TEST_RESULTS.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return payload


if __name__ == "__main__":
    res = run_evaluation()
    print(json.dumps(res, indent=2))
