"""Phase 8 API: the business advisor, the business profile (setup questions) and the business packs.

Everyone in the shop can read suggestions and packs. Only the owner and managers can change the profile or
switch a pack on; switching a pack on records each added rule as an undoable change.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required

from backend.app import advisor, business_packs
from backend.app.validation import int_arg
from backend.app.extensions import db
from backend.app.models import AuditLog, Camera, Organization

advisor_bp = Blueprint("advisor", __name__, url_prefix="/api/advisor")
MAX_GOALS = len(advisor.GOALS)


def _org_id() -> int:
    return int(get_jwt()["org_id"])


def _can_edit() -> bool:
    return str(get_jwt().get("role") or "") in ("owner", "manager")


def _forbidden():
    return jsonify({"error": "Only the owner or a manager can change this"}), 403


@advisor_bp.get("/suggestions")
@jwt_required()
def get_suggestions():
    try:
        days = int_arg("days", advisor.DAYS, 1, 90)
    except ValueError:
        return jsonify({"error": "days must be a number"}), 400
    return jsonify(advisor.suggest(_org_id(), days=days))


def _profile_options(org_id: int) -> dict[str, Any]:
    cams = Camera.query.filter_by(organization_id=org_id).order_by(Camera.id).all()
    return {"business_types": [{"key": k, "name": p["name"]} for k, p in business_packs.PACKS.items()],
            "goals": [{"key": k, "label": v} for k, v in advisor.GOALS.items()],
            "views": [{"key": k, "label": v} for k, v in advisor.VIEW_LABEL.items()],
            "cameras": [c.name for c in cams]}


@advisor_bp.get("/profile")
@jwt_required()
def get_profile():
    org = db.session.get(Organization, _org_id())
    return jsonify({"business_type": business_packs.pack_key(org.business_type) if org else None,
                    "profile": dict((org.business_profile if org else None) or {}),
                    "options": _profile_options(_org_id())})


@advisor_bp.put("/profile")
@jwt_required()
def put_profile():
    if not _can_edit():
        return _forbidden()
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "Expected a JSON object"}), 400
    org = db.session.get(Organization, _org_id())
    btype = body.get("business_type")
    if btype is not None and (not isinstance(btype, str) or btype not in business_packs.PACKS):
        return jsonify({"error": f"business_type must be one of {', '.join(business_packs.PACKS)}"}), 400
    goals = body.get("goals", [])
    if not isinstance(goals, list) or len(goals) > MAX_GOALS or any(not isinstance(g, str) or g not in advisor.GOALS for g in goals):
        return jsonify({"error": "goals must be a list of known goals"}), 400
    views = body.get("camera_views", {})
    camera_names = [c.name for c in Camera.query.filter_by(organization_id=_org_id()).all()]
    names = {name for name in camera_names if camera_names.count(name) == 1}
    if not isinstance(views, dict) or any(k not in names or not isinstance(v, str) or v not in advisor.VIEWS for k, v in views.items()):
        return jsonify({"error": "camera_views must map your camera names to known views"}), 400
    if "business_type" in body:
        org.business_type = btype or "other"
    org.business_profile = {"goals": sorted(set(goals)), "camera_views": dict(views)}
    db.session.add(AuditLog(organization_id=_org_id(), user_id=int(get_jwt_identity()),
                            action="UPDATE_BUSINESS_PROFILE",
                            detail=f"type {org.business_type}, {len(goals)} goals, {len(views)} camera views"))
    db.session.commit()
    return jsonify({"business_type": business_packs.pack_key(org.business_type),
                    "profile": org.business_profile})


@advisor_bp.get("/packs")
@jwt_required()
def list_packs():
    org_id = _org_id()
    return jsonify({"packs": [{"key": k, "name": p["name"], "summary": p.get("summary", ""),
                               "rules": len(p["rules"]), "applied": business_packs.applied(org_id, k)}
                              for k, p in business_packs.PACKS.items()]})


@advisor_bp.get("/packs/<key>")
@jwt_required()
def get_pack(key: str):
    if key not in business_packs.PACKS:
        return jsonify({"error": "No such pack"}), 404
    return jsonify({**business_packs.preview(_org_id(), key),
                    "applied": business_packs.applied(_org_id(), key)})


@advisor_bp.post("/packs/<key>/apply")
@jwt_required()
def apply_pack(key: str):
    if not _can_edit():
        return _forbidden()
    if key not in business_packs.PACKS:
        return jsonify({"error": "No such pack"}), 404
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "Expected a JSON object"}), 400
    if body.get("confirm") is not True:
        return jsonify({"error": "Confirm first: send {\"confirm\": true} after showing the preview"}), 400
    token = body.get("preview_token")
    if not isinstance(token, str):
        return jsonify({"error": "Review the pack preview before applying"}), 400
    try:
        return jsonify(business_packs.apply(_org_id(), int(get_jwt_identity()), key, token))
    except ValueError as exc:
        db.session.rollback()
        return jsonify({"error": str(exc)}), 409
