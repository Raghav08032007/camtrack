"""Accuracy measurement (Phase 2): detection precision/recall, counting error, event precision/recall,
false alerts per camera per day, latency percentiles, and the status gates.

Rules: only items a person confirmed count; a metric with no confirmed data is None (never 0 or 100);
nothing here reads video or calls a model, so the same numbers come out every time for the same labels.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Optional, Sequence

# Promotion gates from the build plan.
REAL_MIN_PRECISION = 0.85
BETA_MIN_PRECISION = 0.70
REAL_MAX_FALSE_ALERTS_PER_DAY = 5.0
REAL_MIN_LIVE_HOURS = 24.0

# Notices about the system itself, not detections: kept out of detection precision and false-alert figures.
NOTICE_TYPES = frozenset({"camera_health", "camera_dark_blocked", "camera_blurred", "camera_moved", "test_alert"})

# Minimum confirmed samples before any gate can pass (docs/DECISIONS.md, Phase 2): with fewer, one lucky
# or unlucky item swings precision by several points (3 of 3 correct would read as 100%).
MIN_CONFIRMED = {"detections": 200, "events": 50, "count_clips": 10}

Box = Sequence[float]  # [x1, y1, x2, y2], normalised 0..1


def iou(a: Box, b: Box) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def match_boxes(pred: list[dict[str, Any]], truth: list[dict[str, Any]], label: str,
                iou_min: float = 0.5, conf_min: float = 0.0) -> tuple[int, int, int]:
    """Greedy one-to-one matching, highest confidence first. Returns (true positives, false positives, misses)."""
    p = sorted((b for b in pred if b.get("label") == label and float(b.get("conf", 1.0)) >= conf_min),
               key=lambda b: -float(b.get("conf", 1.0)))
    t = [b for b in truth if b.get("label") == label]
    used: set[int] = set()
    tp = 0
    for pb in p:
        best, best_j = 0.0, -1
        for j, tb in enumerate(t):
            if j in used:
                continue
            v = iou(pb["box"], tb["box"])
            if v > best:
                best, best_j = v, j
        if best_j >= 0 and best >= iou_min:
            used.add(best_j)
            tp += 1
    return tp, len(p) - tp, len(t) - tp


def _ratio(num: int, den: int) -> Optional[float]:
    return round(num / den, 4) if den > 0 else None


def detection_scores(pred_frames: dict[str, list[dict[str, Any]]], label_frames: dict[str, dict[str, Any]],
                     label: str, iou_min: float = 0.5, conf_min: float = 0.0) -> dict[str, Any]:
    """Precision/recall for one object label over the frames a person confirmed."""
    tp = fp = fn = frames = 0
    for idx, lab in label_frames.items():
        if not lab.get("confirmed"):
            continue
        frames += 1
        a, b, c = match_boxes(pred_frames.get(str(idx), []), lab.get("boxes", []), label, iou_min, conf_min)
        tp, fp, fn = tp + a, fp + b, fn + c
    return {"label": label, "frames": frames, "objects": tp + fn, "tp": tp, "fp": fp, "fn": fn,
            "precision": _ratio(tp, tp + fp), "recall": _ratio(tp, tp + fn)}


def counting_error(clips: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """clips: {pred_in, pred_out, true_in, true_out, confirmed}. Error = |pred - true| summed over in and out."""
    n = abs_err = true_total = 0
    per_clip = []
    for c in clips:
        if not c.get("confirmed"):
            continue
        err = abs(int(c["pred_in"]) - int(c["true_in"])) + abs(int(c["pred_out"]) - int(c["true_out"]))
        n += 1
        abs_err += err
        true_total += int(c["true_in"]) + int(c["true_out"])
        per_clip.append(err)
    return {"clips": n, "true_crossings": true_total, "abs_error_total": abs_err,
            "mean_abs_error_per_clip": round(abs_err / n, 3) if n else None,
            "relative_error": _ratio(abs_err, true_total)}


def event_scores(verdicts: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """verdicts: {type, verdict in correct|wrong|unsure|missed}. 'missed' = a real event the model did not raise."""
    out: dict[str, dict[str, Any]] = {}
    for v in verdicts:
        s = out.setdefault(str(v["type"]), {"correct": 0, "wrong": 0, "unsure": 0, "missed": 0})
        if v.get("verdict") in s:
            s[v["verdict"]] += 1
    for s in out.values():
        s["precision"] = _ratio(s["correct"], s["correct"] + s["wrong"])
        s["recall"] = _ratio(s["correct"], s["correct"] + s["missed"])
    return out


def false_alerts_per_day(wrong_alerts: int, covered_hours: float) -> Optional[float]:
    if covered_hours <= 0:
        return None
    return round(wrong_alerts / (covered_hours / 24.0), 2)


def wilson_interval(successes: int, total: int, z: float = 1.959964) -> Optional[tuple[float, float]]:
    """95% Wilson score interval for a proportion (None when there is no data). Shown next to precision so a
    small sample reads as uncertain: 9 of 10 correct is 90%, but the interval is about 60% to 98%."""
    if total <= 0:
        return None
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return (round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4))


def percentile(values: Sequence[float], q: float) -> Optional[float]:
    """Nearest-rank percentile (q in 0..100); None for no data."""
    vals = sorted(float(v) for v in values)
    if not vals:
        return None
    rank = max(1, math.ceil(q / 100.0 * len(vals)))
    return round(vals[rank - 1], 3)


def gate_status(*, precision: Optional[float], confirmed: int, min_confirmed: int,
                false_alerts_per_day: Optional[float] = None, live_hours: float = 0.0,
                e2e_passed: bool = False) -> dict[str, Any]:
    """Status from the build-plan gates. REAL: precision >= 85%, <= 5 false alerts per camera per day over
    >= 24 h of live run, and a passing end-to-end test. BETA: precision >= 70%. Otherwise EXPERIMENTAL."""
    reasons: list[str] = []
    if precision is None or confirmed < min_confirmed:
        reasons.append(f"not enough confirmed labels ({confirmed} of {min_confirmed})")
        return {"status": "EXPERIMENTAL", "reasons": reasons}
    if precision < BETA_MIN_PRECISION:
        reasons.append(f"precision {precision:.1%} is below {BETA_MIN_PRECISION:.0%}")
        return {"status": "EXPERIMENTAL", "reasons": reasons}
    real_ok = True
    if precision < REAL_MIN_PRECISION:
        real_ok = False
        reasons.append(f"precision {precision:.1%} is below {REAL_MIN_PRECISION:.0%}")
    if false_alerts_per_day is None or live_hours < REAL_MIN_LIVE_HOURS:
        real_ok = False
        reasons.append(f"needs a reviewed live run of {REAL_MIN_LIVE_HOURS:.0f} h (have {live_hours:.1f} h)")
    elif false_alerts_per_day > REAL_MAX_FALSE_ALERTS_PER_DAY:
        real_ok = False
        reasons.append(f"{false_alerts_per_day} false alerts per camera per day (max {REAL_MAX_FALSE_ALERTS_PER_DAY:.0f})")
    if not e2e_passed:
        real_ok = False
        reasons.append("no passing end-to-end test")
    return {"status": "REAL" if real_ok else "BETA", "reasons": reasons}
