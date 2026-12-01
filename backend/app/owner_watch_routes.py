"""Owner Prompt Watch & Activity Reporting Routes (Phase 32).
Prefix: /api/owner-watch
"""

from __future__ import annotations

import numpy as np
from flask import Blueprint, jsonify, request

from edge_core.owner_prompt_tracker import OwnerPromptTracker

owner_watch_bp = Blueprint("owner_watch", __name__, url_prefix="/api/owner-watch")
VALID_VERTICALS = {"retail", "restaurant", "industrial", "services", "farming"}


@owner_watch_bp.post("/watches")
def register_watch():
    body = request.json or {}
    vertical = str(body.get("vertical", "restaurant")).lower()
    prompt = str(body.get("owner_prompt", "")).strip()
    if vertical not in VALID_VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    if not prompt:
        return jsonify({"error": "owner_prompt is required"}), 400
    entry = OwnerPromptTracker.register_watch(
        vertical=vertical,
        owner_prompt=prompt,
        camera_name=body.get("camera_name", "Main Camera"),
        zone_name=body.get("zone_name", "Primary Zone"),
        language=body.get("language", "en"),
        notify_channels=body.get("notify_channels"),
    )
    return jsonify(entry), 201


@owner_watch_bp.get("/watches")
def list_watches():
    vertical = request.args.get("vertical")
    return jsonify({"watches": OwnerPromptTracker.list_watches(vertical)}), 200


@owner_watch_bp.post("/analyze")
def analyze_sample():
    body = request.json or {}
    vertical = str(body.get("vertical", "restaurant")).lower()
    prompt = str(body.get("owner_prompt", "")).strip()
    if vertical not in VALID_VERTICALS:
        return jsonify({"error": f"Unknown vertical: {vertical}"}), 400
    if not prompt:
        return jsonify({"error": "owner_prompt is required"}), 400

    n_frames = max(1, min(10, int(body.get("n_frames", 3))))
    rng = np.random.default_rng(seed=42)
    frames = [rng.integers(0, 256, (240, 320, 3), dtype=np.uint8) for _ in range(n_frames)]

    detections = body.get("detections_per_frame")
    actions = body.get("actions_observed")
    labor_present = body.get("labor_present")

    result = OwnerPromptTracker.process_video_sample(
        vertical=vertical,
        owner_prompt=prompt,
        frames=frames,
        detections_per_frame=detections,
        actions_observed=actions,
        labor_present=int(labor_present) if labor_present is not None else None,
        camera_name=body.get("camera_name", "Main Camera"),
        zone_name=body.get("zone_name", "Primary Zone"),
        language=body.get("language", "en"),
        watch_id=body.get("watch_id"),
        use_gemini=bool(body.get("use_gemini", False)),
    )
    return jsonify(result), 200


@owner_watch_bp.get("/notes")
def list_notes():
    vertical = request.args.get("vertical")
    unack = request.args.get("unacknowledged", "false").lower() == "true"
    notes = OwnerPromptTracker.list_notes(vertical=vertical, unacknowledged_only=unack)
    return jsonify({"notes": notes, "total": len(notes)}), 200


@owner_watch_bp.post("/notes/<note_id>/ack")
def acknowledge_note(note_id):
    note = OwnerPromptTracker.acknowledge_note(note_id)
    if not note:
        return jsonify({"error": "Note not found"}), 404
    return jsonify(note), 200


@owner_watch_bp.get("/digest")
def owner_digest():
    vertical = request.args.get("vertical")
    language = request.args.get("language", "en")
    return jsonify(OwnerPromptTracker.build_owner_digest(vertical=vertical, language=language)), 200
