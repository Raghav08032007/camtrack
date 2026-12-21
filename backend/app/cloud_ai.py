"""Cloud AI egress guard: frames or text leave the site only for opted-in organizations, and every egress is audit-logged."""

from flask import jsonify
from flask_jwt_extended import get_jwt

from backend.app.extensions import db
from backend.app.models import AuditLog, Organization


def _user_id():
    from flask_jwt_extended import get_jwt_identity
    try:
        return int(get_jwt_identity())
    except (TypeError, ValueError):
        return None


def require_cloud_ai_opt_in(detail: str):
    """Return a 403 response if the org has not opted in; otherwise write an audit entry and return None."""
    org_id = int(get_jwt()["org_id"])
    org = db.session.get(Organization, org_id)
    if not org or not getattr(org, "cloud_ai_opt_in", False):
        return jsonify({
            "error": "Cloud AI is disabled by default for privacy. Opt in via PATCH /api/org/cloud-ai-opt-in.",
            "reason_code": "CLOUD_AI_OPT_IN_REQUIRED",
        }), 403
    db.session.add(AuditLog(
        organization_id=org_id,
        user_id=_user_id(),
        action="cloud_ai_frame_egress",
        detail=detail[:255],
    ))
    db.session.commit()
    return None
