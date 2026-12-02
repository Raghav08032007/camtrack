"""
Vertical Training & Market Launch Routes for CamTrack API.
Prefix: /api/verticals
"""

import logging
import numpy as np
from flask import Blueprint, jsonify, request

from edge_core.vertical_training.annotation_schema import (
    get_schema, get_class_names, get_alert_classes, get_critical_classes, VERTICAL_SCHEMAS
)
from edge_core.vertical_training.dataset_collector import generate_synthetic_dataset, dataset_stats
from edge_core.vertical_training.training_pipeline import VerticalTrainer, train_all_verticals
from edge_core.vertical_training.model_registry import get_registry
from edge_core.vertical_training.vertical_inference import VerticalInferenceEngine
from edge_core.vertical_training.market_tiers import (
    get_all_tiers, get_vertical_gtm, get_full_market_plan, VERTICAL_GO_TO_MARKET
)

logger = logging.getLogger(__name__)
verticals_bp = Blueprint("verticals_ai", __name__, url_prefix="/api/verticals")

VERTICALS = ["retail", "restaurant", "industrial", "services", "farming"]


# ------------------------------------------------------------------ #
# Schema & Class Info
# ------------------------------------------------------------------ #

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


# ------------------------------------------------------------------ #
# Dataset Collection
# ------------------------------------------------------------------ #

@verticals_bp.route("/dataset/generate/<vertical>", methods=["POST"])
def generate_dataset(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    n = request.json.get("n_samples", 100) if request.is_json else 100
    summary = generate_synthetic_dataset(vertical, n_samples=int(n))
    return jsonify(summary), 200


@verticals_bp.route("/dataset/generate-all", methods=["POST"])
def generate_all_datasets():
    n = request.json.get("n_samples", 100) if request.is_json else 100
    results = {}
    for v in VERTICALS:
        results[v] = generate_synthetic_dataset(v, n_samples=int(n))
    return jsonify({"status": "ok", "results": results}), 200


@verticals_bp.route("/dataset/stats/<vertical>", methods=["GET"])
def dataset_stats_route(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    return jsonify(dataset_stats(vertical)), 200


# ------------------------------------------------------------------ #
# Training
# ------------------------------------------------------------------ #

@verticals_bp.route("/train/<vertical>", methods=["POST"])
def train_vertical(vertical):
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    body = request.json or {}
    epochs = int(body.get("epochs", 50))
    n_synthetic = int(body.get("n_synthetic", 200))
    test_mode = bool(body.get("test_mode", True))

    trainer = VerticalTrainer(vertical, epochs=epochs, test_mode=test_mode)
    report = trainer.train(n_synthetic=n_synthetic)
    return jsonify(report), 200


@verticals_bp.route("/train-all", methods=["POST"])
def train_all():
    body = request.json or {}
    epochs = int(body.get("epochs", 50))
    test_mode = bool(body.get("test_mode", True))
    report = train_all_verticals(epochs=epochs, test_mode=test_mode)
    return jsonify(report), 200


# ------------------------------------------------------------------ #
# Model Registry
# ------------------------------------------------------------------ #

@verticals_bp.route("/models", methods=["GET"])
def list_models():
    registry = get_registry()
    return jsonify({"models": registry.list_models()}), 200


@verticals_bp.route("/models/<vertical>", methods=["GET"])
def model_info(vertical):
    registry = get_registry()
    models = {m["vertical"]: m for m in registry.list_models()}
    if vertical not in models:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    return jsonify(models[vertical]), 200


# ------------------------------------------------------------------ #
# Inference Demo
# ------------------------------------------------------------------ #

@verticals_bp.route("/infer/<vertical>", methods=["POST"])
def infer(vertical):
    """
    Demo inference endpoint. Accepts optional JSON frame_shape [H, W, C].
    Uses stub detection if no real model available.
    """
    if vertical not in VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    body = request.json or {}
    shape = body.get("frame_shape", [480, 640, 3])
    rng = np.random.default_rng(seed=0)
    frame = rng.integers(0, 256, shape, dtype=np.uint8)

    engine = VerticalInferenceEngine(vertical)
    result = engine.analyze_frame(frame)
    return jsonify(result), 200


@verticals_bp.route("/infer-all", methods=["POST"])
def infer_all():
    """Run demo inference on all verticals."""
    rng = np.random.default_rng(seed=0)
    frame = rng.integers(0, 256, [480, 640, 3], dtype=np.uint8)
    results = {}
    for v in VERTICALS:
        engine = VerticalInferenceEngine(v)
        results[v] = engine.analyze_frame(frame)
    return jsonify({"status": "ok", "results": results}), 200


# ------------------------------------------------------------------ #
# Market Launch
# ------------------------------------------------------------------ #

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


@verticals_bp.route("/market/gtm-all", methods=["GET"])
def market_gtm_all():
    return jsonify(VERTICAL_GO_TO_MARKET), 200


# ------------------------------------------------------------------ #
# Full Vertical Dashboard (all info at once)
# ------------------------------------------------------------------ #

@verticals_bp.route("/dashboard", methods=["GET"])
def dashboard():
    registry = get_registry()
    models = {m["vertical"]: m for m in registry.list_models()}

    out = {}
    for v in VERTICALS:
        schema = get_schema(v)
        out[v] = {
            "schema": schema,
            "class_names": get_class_names(v),
            "alert_classes": get_alert_classes(v),
            "critical_classes": get_critical_classes(v),
            "model": models.get(v, {}),
            "gtm": VERTICAL_GO_TO_MARKET.get(v, {}),
        }

    return jsonify({
        "status": "ok",
        "verticals": VERTICALS,
        "dashboard": out,
        "market_plan": get_full_market_plan(),
    }), 200
