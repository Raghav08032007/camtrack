"""Multi-sample accuracy, precision, recall, F1, and latency benchmark harness."""

from __future__ import annotations

import time
from typing import Any

import numpy as np

from edge_core.bytetrack import ByteTracker
from edge_core.energy import analyze_energy_waste
from edge_core.fall_detection import analyse_fall_from_boxes
from edge_core.fire_smoke import analyse_frame_for_fire_smoke


def _prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def run_multi_sample_benchmark() -> dict[str, Any]:
    """Run deterministic multi-sample accuracy & latency checks across core vision modules."""
    results: dict[str, Any] = {}

    # 1. Fire & Smoke (6 samples: 3 fire/smoke positives, 3 normal negatives)
    t0 = time.perf_counter()
    fire_samples = [
        (np.dstack([np.full((60, 60), 20), np.full((60, 60), 95), np.full((60, 60), 225)]).astype(np.uint8), True),
        (np.dstack([np.full((60, 60), 15), np.full((60, 60), 110), np.full((60, 60), 235)]).astype(np.uint8), True),
        (np.full((60, 60, 3), 155, dtype=np.uint8), True),   # smoke
        (np.full((60, 60, 3), 40, dtype=np.uint8), False),   # dark room
        (np.dstack([np.full((60, 60), 200), np.full((60, 60), 100), np.full((60, 60), 30)]).astype(np.uint8), False),  # blue wall
        (np.dstack([np.full((60, 60), 40), np.full((60, 60), 160), np.full((60, 60), 40)]).astype(np.uint8), False),   # green
    ]
    tp = fp = fn = 0
    for frame, expected in fire_samples:
        out = analyse_frame_for_fire_smoke(frame)
        pred = out["fire"] or out["smoke"]
        if pred and expected:
            tp += 1
        elif pred and not expected:
            fp += 1
        elif not pred and expected:
            fn += 1
    results["fire_smoke"] = {
        **_prf(tp, fp, fn),
        "samples": len(fire_samples),
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
    }

    # 2. Fall Detection (6 samples: 3 fallen, 3 upright)
    t0 = time.perf_counter()
    fall_samples = [
        ([{"bbox": [0.2, 0.6, 0.7, 0.78]}], True),
        ([{"bbox": [0.1, 0.5, 0.65, 0.72]}], True),
        ([{"bbox": [0.3, 0.7, 0.8, 0.88]}], True),
        ([{"bbox": [0.4, 0.2, 0.52, 0.68]}], False),
        ([{"bbox": [0.1, 0.1, 0.25, 0.55]}], False),
        ([{"bbox": [0.6, 0.2, 0.75, 0.7]}], False),
    ]
    tp = fp = fn = 0
    for boxes, expected in fall_samples:
        pred = analyse_fall_from_boxes(boxes)["fall_detected"]
        if pred and expected:
            tp += 1
        elif pred and not expected:
            fp += 1
        elif not pred and expected:
            fn += 1
    results["fall_detection"] = {
        **_prf(tp, fp, fn),
        "samples": len(fall_samples),
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
    }

    # 3. Energy Waste (4 samples: 2 empty+bright, 2 occupied or dark)
    t0 = time.perf_counter()
    bright = np.full((60, 60, 3), 205, dtype=np.uint8)
    dark = np.full((60, 60, 3), 25, dtype=np.uint8)
    energy_samples = [
        (bright, 0, True),
        (bright, 0, True),
        (bright, 2, False),
        (dark, 0, False),
    ]
    tp = fp = fn = 0
    for fr, cnt, expected in energy_samples:
        pred = analyze_energy_waste(fr, people_count=cnt)["energy_waste_detected"]
        if pred and expected:
            tp += 1
        elif pred and not expected:
            fp += 1
        elif not pred and expected:
            fn += 1
    results["energy_waste"] = {
        **_prf(tp, fp, fn),
        "samples": len(energy_samples),
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
    }

    # 4. ByteTrack Multi-Frame ID Stability (5 frames with occlusion)
    t0 = time.perf_counter()
    tracker = ByteTracker()
    ids = []
    for i, conf in enumerate([0.92, 0.88, 0.22, 0.25, 0.90]):
        shift = i * 0.015
        res = tracker.update([{"label": "person", "confidence": conf, "bbox": [0.2 + shift, 0.2, 0.4 + shift, 0.6]}])
        if res:
            ids.append(res[0]["track_id"])
    id_consistency = 1.0 if len(ids) == 5 and len(set(ids)) == 1 else 0.0
    results["bytetrack"] = {
        "precision": id_consistency,
        "recall": len(ids) / 5.0,
        "f1": id_consistency,
        "samples": 5,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
    }

    avg_f1 = round(sum(m["f1"] for m in results.values()) / len(results), 4)
    return {"overall_f1": avg_f1, "modules": results}
