"""
Worker Efficiency API Routes — CamTrack Phase 31.
Prefix: /api/efficiency
"""
import csv
import io
import logging
from flask import Blueprint, Response, jsonify, request
from edge_core.worker_efficiency import (
    WorkerEfficiencyEngine, PromptMonitor,
    analyze_live_workforce_frame,
    get_full_shift_report, get_all_verticals_efficiency,
    VERTICAL_EFFICIENCY_CONFIG,
)

logger = logging.getLogger(__name__)
efficiency_bp = Blueprint("efficiency", __name__, url_prefix="/api/efficiency")

VERTICALS = list(VERTICAL_EFFICIENCY_CONFIG.keys())


# ── Vertical config & headcount ───────────────────────────────────────────────

@efficiency_bp.get("/config/<vertical>")
def config(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    return jsonify(VERTICAL_EFFICIENCY_CONFIG[vertical]), 200


@efficiency_bp.get("/config")
def all_configs():
    return jsonify(VERTICAL_EFFICIENCY_CONFIG), 200


@efficiency_bp.post("/headcount/<vertical>")
def headcount(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    body = request.json or {}
    n = int(body.get("total_workers", 10))
    engine = WorkerEfficiencyEngine(vertical)
    return jsonify(engine.get_headcount(n)), 200


# ── Worker-level metrics ──────────────────────────────────────────────────────

@efficiency_bp.get("/worker/<vertical>/<worker_id>")
def worker_metrics(vertical, worker_id):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    role = request.args.get("role")
    engine = WorkerEfficiencyEngine(vertical)
    return jsonify(engine.get_worker_metrics(worker_id, role)), 200


# ── Shift report ──────────────────────────────────────────────────────────────

@efficiency_bp.post("/shift/<vertical>")
def shift_report(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    body = request.json or {}
    n_workers = int(body.get("n_workers", 10))
    shift     = body.get("shift", "morning")
    return jsonify(get_full_shift_report(vertical, n_workers, shift)), 200


@efficiency_bp.get("/shift-all")
def shift_all():
    n = int(request.args.get("n_workers", 10))
    return jsonify(get_all_verticals_efficiency(n)), 200


# ── Alerts ────────────────────────────────────────────────────────────────────

@efficiency_bp.get("/alerts/<vertical>")
def alerts(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    n = int(request.args.get("n_workers", 10))
    report = get_full_shift_report(vertical, n)
    return jsonify({
        "vertical":        vertical,
        "total_alerts":    report["total_alerts"],
        "critical_alerts": report["critical_alerts"],
        "high_alerts":     report["high_alerts"],
        "all_alerts":      report["all_alerts"],
    }), 200


@efficiency_bp.get("/alerts-all")
def alerts_all():
    result = {}
    n = int(request.args.get("n_workers", 10))
    for v in VERTICALS:
        report = get_full_shift_report(v, n)
        result[v] = {
            "total_alerts":    report["total_alerts"],
            "critical_alerts": len(report["critical_alerts"]),
        }
    return jsonify(result), 200


# ── Prompt-based custom monitor ───────────────────────────────────────────────

@efficiency_bp.post("/prompt/add")
def add_prompt():
    body = request.json or {}
    vertical = body.get("vertical", "restaurant")
    prompt   = body.get("prompt", "")
    alert_to = body.get("alert_to", "manager")
    interval = int(body.get("check_interval_seconds", 60))
    if not prompt:
        return jsonify({"error": "prompt is required"}), 400
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    pid = PromptMonitor.add_prompt(vertical, prompt, alert_to, interval)
    return jsonify({"prompt_id": pid, "status": "active", "prompt": prompt, "vertical": vertical}), 201


@efficiency_bp.post("/prompt/evaluate/<vertical>")
def evaluate_prompt(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    body   = request.json or {}
    prompt = body.get("prompt", "")
    if not prompt:
        return jsonify({"error": "prompt is required"}), 400
    engine = WorkerEfficiencyEngine(vertical)
    result = engine.evaluate_custom_prompt(prompt)
    return jsonify(result), 200


@efficiency_bp.post("/prompt/evaluate-all/<vertical>")
def evaluate_all_prompts(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    results = PromptMonitor.evaluate_all(vertical)
    return jsonify({"results": results}), 200


@efficiency_bp.get("/prompt/list")
def list_prompts():
    vertical = request.args.get("vertical")
    return jsonify({"prompts": PromptMonitor.list_prompts(vertical)}), 200


@efficiency_bp.delete("/prompt/<prompt_id>")
def remove_prompt(prompt_id):
    ok = PromptMonitor.remove_prompt(prompt_id)
    return jsonify({"removed": ok}), 200 if ok else 404


# ── Dashboard ─────────────────────────────────────────────────────────────────

@efficiency_bp.get("/dashboard")
def dashboard():
    n = int(request.args.get("n_workers", 10))
    all_eff = get_all_verticals_efficiency(n)
    total_alerts = sum(v["total_alerts"] for v in all_eff.values())
    total_critical = sum(v["critical_alerts"] for v in all_eff.values())
    avg_score = round(
        sum(v["team_efficiency_score"] for v in all_eff.values()) / max(len(all_eff), 1), 1
    )
    return jsonify({
        "summary": {
            "verticals":       len(all_eff),
            "avg_efficiency":  avg_score,
            "total_alerts":    total_alerts,
            "total_critical":  total_critical,
        },
        "per_vertical": all_eff,
        "prompt_monitors": PromptMonitor.list_prompts(),
    }), 200


@efficiency_bp.get("/shift/<vertical>/export-csv")
def export_shift_csv(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    n_workers = int(request.args.get("n_workers", 10))
    shift = request.args.get("shift", "morning")
    report = get_full_shift_report(vertical, n_workers, shift)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["vertical", "shift", "worker_id", "role", "efficiency_score", "grade", "alert_count", "metrics_summary"])
    for w in report.get("workers", []):
        metrics_str = "; ".join(f"{k}={v}" for k, v in w.get("metrics", {}).items())
        writer.writerow([
            vertical,
            shift,
            w.get("worker_id"),
            w.get("role"),
            w.get("efficiency_score"),
            w.get("grade"),
            len(w.get("alerts", [])),
            metrics_str,
        ])
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="camtrack_{vertical}_{shift}_efficiency.csv"'},
    )


@efficiency_bp.post("/live-frame/<vertical>")
def live_frame_efficiency(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    import base64
    import cv2
    import numpy as np

    body = request.json or {}
    img_b64 = body.get("image_b64")
    if img_b64:
        raw = base64.b64decode(img_b64.split(",")[-1])
        arr = np.frombuffer(raw, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return jsonify({"error": "Invalid image_b64"}), 400
    else:
        shape = body.get("frame_shape", [240, 320, 3])
        frame = np.zeros(shape, dtype=np.uint8)

    res = analyze_live_workforce_frame(
        vertical=vertical,
        frame=frame,
        owner_prompt=body.get("owner_prompt", ""),
        conf_threshold=float(body.get("conf_threshold", 0.4)),
        detections_override=body.get("detections"),
    )
    return jsonify(res), 200
