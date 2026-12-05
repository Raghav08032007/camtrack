"""Vertical Registry, Real Dataset Stats & Market Tiers Routes (Step 3)."""

import numpy as np
from flask import Blueprint, jsonify, request

from edge_core.vertical_training.annotation_schema import (
    get_alert_classes,
    get_class_names,
    get_critical_classes,
    get_schema,
)
from edge_core.vertical_training.dataset_collector import dataset_stats, export_label_studio_tasks
from edge_core.vertical_training.market_tiers import (
    VERTICAL_GO_TO_MARKET,
    get_all_tiers,
    get_full_market_plan,
    get_vertical_gtm,
)
from edge_core.vertical_training.model_registry import get_registry
from edge_core.vertical_training.vertical_inference import VerticalInferenceEngine

verticals_bp = Blueprint("verticals_ai", __name__, url_prefix="/api/verticals")
VERTICALS = ["retail", "restaurant", "industrial", "services", "farming"]


@verticals_bp.route("/schema/<vertical>", methods=["GET"])
def schema(vertical):
    try:
        return jsonify(get_schema(vertical)), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@verticals_bp.route("/schema", methods=["GET"])
def all_schemas():
    return jsonify({v: get_schema(v) for v in VERTICALS}), 200


@verticals_bp.route("/classes/<vertical>", methods=["GET"])
def classes(vertical):
    try:
        return jsonify({
            "vertical": vertical,
            "class_names": get_class_names(vertical),
            "alert_classes": get_alert_classes(vertical),
            "critical_classes": get_critical_classes(vertical),
        }), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@verticals_bp.route("/dataset/stats/<vertical>", methods=["GET"])
def dataset_stats_route(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    return jsonify(dataset_stats(vertical, version=request.args.get("version", "v1"))), 200


@verticals_bp.route("/dataset/export-label-studio/<vertical>", methods=["GET"])
def export_ls(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    return jsonify({"tasks": export_label_studio_tasks(vertical, version=request.args.get("version", "v1"))}), 200


@verticals_bp.route("/models", methods=["GET"])
def list_models():
    return jsonify({"models": get_registry().list_models()}), 200


@verticals_bp.route("/models/<vertical>", methods=["GET"])
def model_info(vertical):
    models = {m["vertical"]: m for m in get_registry().list_models()}
    if vertical not in models:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    return jsonify(models[vertical]), 200


@verticals_bp.route("/infer/<vertical>", methods=["POST"])
def infer(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    body = request.json or {}
    shape = body.get("frame_shape", [480, 640, 3])
    frame = np.zeros(shape, dtype=np.uint8)
    return jsonify(VerticalInferenceEngine(vertical).analyze_frame(frame)), 200


@verticals_bp.route("/market/tiers", methods=["GET"])
def market_tiers():
    return jsonify({"tiers": get_all_tiers()}), 200


@verticals_bp.route("/market/gtm/<vertical>", methods=["GET"])
def market_gtm(vertical):
    try:
        return jsonify(get_vertical_gtm(vertical)), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@verticals_bp.route("/market/plan", methods=["GET"])
def market_plan():
    return jsonify(get_full_market_plan()), 200


@verticals_bp.route("/market/gtm-all", methods=["GET"])
def market_gtm_all():
    return jsonify(VERTICAL_GO_TO_MARKET), 200


@verticals_bp.route("/tier", methods=["PATCH"])
def update_org_tier():
    from flask_jwt_extended import get_jwt, jwt_required
    from backend.app.extensions import db
    from backend.app.models import Organization
    from edge_core.vertical_training.market_tiers import TIERS

    @jwt_required()
    def _inner():
        org_id = int(get_jwt()["org_id"])
        tier = str((request.json or {}).get("tier", "")).lower()
        if tier not in TIERS:
            return jsonify({"error": f"Unknown tier: {tier}. Choose from {list(TIERS)}"}), 400
        org = db.session.get(Organization, org_id)
        if not org:
            return jsonify({"error": "Organization not found"}), 404
        org.subscription_tier = tier
        db.session.commit()
        return jsonify({"organization_id": org_id, "subscription_tier": tier, "tier_info": TIERS[tier]}), 200

    return _inner()
