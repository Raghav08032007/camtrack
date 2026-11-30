"""
Pain Points Intelligence API Routes for CamTrack.
Prefix: /api/pain-points
"""

import logging
from flask import Blueprint, jsonify, request
from edge_core.pain_points_intelligence import (
    get_all_pain_points, get_pain_point, get_critical_pain_points,
    calculate_roi, get_summary_stats, PAIN_POINTS, CROSS_VERTICAL_PAIN_POINTS
)

logger = logging.getLogger(__name__)
pain_bp = Blueprint("pain_points", __name__, url_prefix="/api/pain-points")

VERTICALS = ["retail", "restaurant", "industrial", "services", "farming"]


@pain_bp.route("/", methods=["GET"])
def all_pain_points():
    vertical = request.args.get("vertical")
    pps = get_all_pain_points(vertical)
    return jsonify({"pain_points": pps, "total": len(pps)}), 200


@pain_bp.route("/summary", methods=["GET"])
def summary():
    return jsonify(get_summary_stats()), 200


@pain_bp.route("/critical", methods=["GET"])
def critical():
    pps = get_critical_pain_points()
    return jsonify({"pain_points": pps, "total": len(pps)}), 200


@pain_bp.route("/vertical/<vertical>", methods=["GET"])
def by_vertical(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    pps = get_all_pain_points(vertical)
    return jsonify({"vertical": vertical, "pain_points": pps, "total": len(pps)}), 200


@pain_bp.route("/detail/<pain_id>", methods=["GET"])
def detail(pain_id):
    pp = get_pain_point(pain_id.upper())
    if not pp:
        return jsonify({"error": f"Pain point not found: {pain_id}"}), 404
    return jsonify(pp), 200


@pain_bp.route("/roi/<vertical>", methods=["GET"])
def roi(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    cameras = int(request.args.get("cameras", 4))
    revenue = int(request.args.get("revenue", 1000000))
    return jsonify(calculate_roi(vertical, cameras, revenue)), 200


@pain_bp.route("/roi/all", methods=["GET"])
def roi_all():
    result = {v: calculate_roi(v) for v in VERTICALS}
    return jsonify(result), 200


@pain_bp.route("/cross-vertical", methods=["GET"])
def cross_vertical():
    return jsonify({"pain_points": CROSS_VERTICAL_PAIN_POINTS, "total": len(CROSS_VERTICAL_PAIN_POINTS)}), 200


@pain_bp.route("/dashboard", methods=["GET"])
def dashboard():
    stats = get_summary_stats()
    per_vertical = {}
    for v in VERTICALS:
        pps = get_all_pain_points(v)
        per_vertical[v] = {
            "pain_points": pps,
            "total": len(pps),
            "critical": sum(1 for pp in pps if pp["severity"] == "critical"),
            "monthly_loss_inr": sum(pp.get("avg_loss_inr_per_month", 0) for pp in pps),
            "roi": calculate_roi(v),
        }
    return jsonify({
        "summary": stats,
        "per_vertical": per_vertical,
        "cross_vertical": CROSS_VERTICAL_PAIN_POINTS,
    }), 200
