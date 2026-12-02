"""Owner Prompt Watch & Activity Reporting Routes (Phase 32 + Phase 33 DB Persistence).
Prefix: /api/owner-watch
"""

from __future__ import annotations

import json
import numpy as np
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, verify_jwt_in_request

from backend.app.extensions import db
from backend.app.models import OwnerActivityNote, OwnerWatchRule, utcnow
from edge_core.owner_prompt_tracker import OwnerPromptTracker, REPORT_HEADERS

owner_watch_bp = Blueprint("owner_watch", __name__, url_prefix="/api/owner-watch")
VALID_VERTICALS = {"retail", "restaurant", "industrial", "services", "farming"}


def _optional_org_id() -> int | None:
    try:
        verify_jwt_in_request(optional=True)
        claims = get_jwt()
        return int(claims["org_id"]) if claims and "org_id" in claims else None
    except Exception:
        return None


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
    row = OwnerWatchRule(
        watch_id=entry["watch_id"],
        organization_id=_optional_org_id(),
        vertical=entry["vertical"],
        owner_prompt=entry["owner_prompt"],
        camera_name=entry["camera_name"],
        zone_name=entry["zone_name"],
        language=entry["language"],
        notify_channels_json=json.dumps(entry["notify_channels"]),
        active=True,
        noted_count=0,
    )
    db.session.add(row)
    db.session.commit()
    return jsonify(row.to_dict()), 201


@owner_watch_bp.get("/watches")
def list_watches():
    vertical = request.args.get("vertical")
    org_id = _optional_org_id()
    q = OwnerWatchRule.query
    if org_id is not None:
        q = q.filter((OwnerWatchRule.organization_id == org_id) | (OwnerWatchRule.organization_id.is_(None)))
    if vertical:
        q = q.filter_by(vertical=vertical.lower())
    rows = q.order_by(OwnerWatchRule.created_at.desc()).all()
    return jsonify({"watches": [r.to_dict() for r in rows]}), 200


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
    watch_id = body.get("watch_id")
    org_id = _optional_org_id()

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
        watch_id=watch_id,
        use_gemini=bool(body.get("use_gemini", False)),
    )

    note = result.get("note")
    if note:
        db_note = OwnerActivityNote(
            note_id=note["note_id"],
            watch_id=note.get("watch_id"),
            organization_id=org_id,
            vertical=note["vertical"],
            camera_name=note["camera_name"],
            zone_name=note["zone_name"],
            owner_prompt=note["owner_prompt"],
            frames_analyzed=note["frames_analyzed"],
            unique_tracked_ids=note["unique_tracked_ids"],
            people_count=note["people_count"],
            things_count=note["things_count"],
            labor_present=note["labor_present"],
            team_efficiency_score=note["team_efficiency_score"],
            actions_json=json.dumps(note["actions_observed"]),
            triggers_json=json.dumps(note["matched_triggers"]),
            severity=note["severity"],
            reported_to_owner=True,
            acknowledged=False,
        )
        db.session.add(db_note)
        if watch_id:
            rule = OwnerWatchRule.query.filter_by(watch_id=watch_id).first()
            if rule:
                rule.noted_count += 1
                rule.last_evaluated_at = utcnow()
        db.session.commit()

    return jsonify(result), 200


@owner_watch_bp.get("/notes")
def list_notes():
    vertical = request.args.get("vertical")
    unack = request.args.get("unacknowledged", "false").lower() == "true"
    org_id = _optional_org_id()
    q = OwnerActivityNote.query
    if org_id is not None:
        q = q.filter((OwnerActivityNote.organization_id == org_id) | (OwnerActivityNote.organization_id.is_(None)))
    if vertical:
        q = q.filter_by(vertical=vertical.lower())
    if unack:
        q = q.filter_by(acknowledged=False)
    rows = q.order_by(OwnerActivityNote.created_at.desc()).limit(100).all()
    notes = [r.to_dict() for r in rows]
    return jsonify({"notes": notes, "total": len(notes)}), 200


@owner_watch_bp.post("/notes/<note_id>/ack")
def acknowledge_note(note_id):
    db_note = OwnerActivityNote.query.filter_by(note_id=note_id).first()
    if db_note:
        db_note.acknowledged = True
        db_note.acknowledged_at = utcnow()
        db.session.commit()
        OwnerPromptTracker.acknowledge_note(note_id)
        return jsonify(db_note.to_dict()), 200
    note = OwnerPromptTracker.acknowledge_note(note_id)
    if not note:
        return jsonify({"error": "Note not found"}), 404
    return jsonify(note), 200


@owner_watch_bp.get("/digest")
def owner_digest():
    vertical = request.args.get("vertical")
    language = request.args.get("language", "en")
    org_id = _optional_org_id()
    q_notes = OwnerActivityNote.query
    q_watches = OwnerWatchRule.query.filter_by(active=True)
    if org_id is not None:
        q_notes = q_notes.filter((OwnerActivityNote.organization_id == org_id) | (OwnerActivityNote.organization_id.is_(None)))
        q_watches = q_watches.filter((OwnerWatchRule.organization_id == org_id) | (OwnerWatchRule.organization_id.is_(None)))
    if vertical:
        q_notes = q_notes.filter_by(vertical=vertical.lower())
        q_watches = q_watches.filter_by(vertical=vertical.lower())

    rows = q_notes.order_by(OwnerActivityNote.created_at.desc()).limit(50).all()
    notes = [r.to_dict() for r in rows]
    return jsonify({
        "header": REPORT_HEADERS.get(language, REPORT_HEADERS["en"]),
        "language": language,
        "vertical": vertical or "all",
        "total_noted_activities": len(notes),
        "critical_count": sum(1 for n in notes if n["severity"] == "critical"),
        "unacknowledged_count": sum(1 for n in notes if not n["acknowledged"]),
        "watches_active": q_watches.count(),
        "recent_notes": notes[:20],
        "generated_at": utcnow().isoformat() + "Z",
    }), 200
