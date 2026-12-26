"""Score the model against confirmed labels and write docs/plan-v2/phase2_accuracy.json.

Only confirmed labels count (see label_server.py). Customer footage, public benchmarks and the test relay are
scored separately and never mixed; only customer footage can move a feature's status (see gates.py).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from edge_core.accuracy import (  # noqa: E402
    MIN_CONFIRMED, counting_error, detection_scores, event_scores, percentile)
from scripts.phase2.evalstore import SOURCES, EvalStore  # noqa: E402

DEFAULT_OUT = REPO / "docs" / "plan-v2" / "phase2_accuracy.json"
DETECT_LABELS = ("person", "car", "truck", "bus", "motorcycle")

# What each footage-measured feature is judged on: the events it raises, the objects it relies on, and
# whether it counts line crossings. "events_and_clips" is every alert an owner would receive.
FEATURE_MEASURES: dict[str, dict[str, Any]] = {
    "zones_and_line_cross": {"events": ["intrusion", "after_hours", "loitering"], "detect": ["person"], "counting": True},
    "operational_service_monitor": {"events": ["queue_surge", "queue_walkaway", "counter_unstaffed"], "detect": ["person"]},
    "industrial_gate_pack": {"events": ["vehicle_gate_entry", "vehicle_gate_dwell"], "detect": ["car", "truck", "bus", "motorcycle"]},
    "fall_hint_assistive": {"events": ["fall_assistive_experimental"], "detect": ["person"]},
    "fire_smoke_heuristic": {"events": ["fire_smoke_experimental"]},
    "events_and_clips": {"events": "*"},
}
NOTICE_EVENTS = {"camera_dark_blocked", "camera_blurred", "camera_moved"}


def _sum_detection(parts: list[dict[str, Any]], label: str) -> dict[str, Any]:
    tp = sum(p["tp"] for p in parts)
    fp = sum(p["fp"] for p in parts)
    fn = sum(p["fn"] for p in parts)
    return {"label": label, "frames": sum(p["frames"] for p in parts), "objects": tp + fn, "tp": tp, "fp": fp, "fn": fn,
            "precision": round(tp / (tp + fp), 4) if tp + fp else None,
            "recall": round(tp / (tp + fn), 4) if tp + fn else None}


def score_source(items: list[tuple[dict, Optional[dict], Optional[dict]]]) -> dict[str, Any]:
    """items: (manifest entry, predictions, labels) for one footage source."""
    det_parts: dict[str, list] = {lab: [] for lab in DETECT_LABELS}
    det_by_light: dict[str, dict[str, list]] = {}
    count_rows, verdicts, detect_ms = [], [], []
    cameras, labelled = set(), 0
    for entry, pred, labels in items:
        cameras.add(entry["camera"])
        if not pred:
            continue
        detect_ms.extend([pred["latency"]["detect_ms"]["p50"]] if pred["latency"]["detect_ms"]["p50"] is not None else [])
        if not labels:
            continue
        labelled += 1
        light = (labels.get("conditions") or {}).get("light") or (entry.get("conditions") or {}).get("light") or "unknown"
        pred_frames = {k: v["boxes"] for k, v in pred["frames"].items()}
        for lab in DETECT_LABELS:
            s = detection_scores(pred_frames, labels.get("frames") or {}, lab)
            det_parts[lab].append(s)
            det_by_light.setdefault(light, {}).setdefault(lab, []).append(s)
        counts = labels.get("counts") or {}
        for zid, c in (counts.get("lines") or {}).items():
            got = (pred.get("counts") or {}).get(zid) or {}
            count_rows.append({"clip": entry["id"], "confirmed": counts.get("confirmed"), "pred_in": got.get("in", 0),
                               "pred_out": got.get("out", 0), "true_in": c["in"], "true_out": c["out"]})
        if labels.get("events_confirmed"):
            verdicts.extend({"type": e["type"], "verdict": e["verdict"]} for e in labels.get("events") or [])
    detection = {lab: _sum_detection(p, lab) for lab, p in det_parts.items()}
    detection = {lab: d for lab, d in detection.items() if d["objects"] or d["fp"]}
    by_light = {light: {lab: _sum_detection(p, lab) for lab, p in labs.items()} for light, labs in det_by_light.items()}
    by_light = {light: {lab: d for lab, d in labs.items() if d["objects"] or d["fp"]} for light, labs in by_light.items()}
    events = event_scores(verdicts)
    counting = counting_error(count_rows)

    features = {}
    for fid, m in FEATURE_MEASURES.items():
        types = [t for t in events if t not in NOTICE_EVENTS] if m["events"] == "*" else m["events"]
        agg = {"correct": 0, "wrong": 0, "unsure": 0, "missed": 0}
        for t in types:
            for k in agg:
                agg[k] += (events.get(t) or {}).get(k, 0)
        rated = agg["correct"] + agg["wrong"]
        feat = {"event_types": types, **agg, "rated_events": rated,
                "event_precision": round(agg["correct"] / rated, 4) if rated else None,
                "event_recall": round(agg["correct"] / (agg["correct"] + agg["missed"]), 4) if agg["correct"] + agg["missed"] else None}
        if m.get("detect"):
            feat["detection"] = {lab: detection[lab] for lab in m["detect"] if lab in detection}
        if m.get("counting"):
            feat["counting"] = counting
        features[fid] = feat
    return {"clips": len(items), "clips_labelled": labelled, "cameras": sorted(cameras),
            "detection": detection, "detection_by_light": by_light, "counting": counting, "events": events,
            "detector_p50_ms_per_clip": {"n": len(detect_ms), "median_of_clip_p50": percentile(detect_ms, 50)},
            "features": features}


def score_store(store: EvalStore) -> dict[str, Any]:
    grouped: dict[str, list] = {s: [] for s in SOURCES}
    for entry in store.clips():
        grouped[entry["source"]].append((entry, store.predictions(entry["id"]), store.labels(entry["id"])))
    return {
        "schema": 1, "generated_at": datetime.now(timezone.utc).isoformat(),
        "rules": {"min_confirmed": MIN_CONFIRMED, "iou_match": 0.5,
                  "note": "Only confirmed labels count. 'unsure' verdicts are left out of precision. Sources are never "
                          "mixed; only customer footage can change a feature's status."},
        "by_source": {s: score_source(items) for s, items in grouped.items()},
    }


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--eval-dir", default=None)
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args(argv)
    result = score_store(EvalStore(args.eval_dir))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    for src, r in result["by_source"].items():
        print(f"{src}: {r['clips']} clips, {r['clips_labelled']} labelled")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
