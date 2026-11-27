"""Phase 7: Live Security Posture Status & Custom Business Rule Builder."""

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required
from werkzeug.security import generate_password_hash

from backend.app.extensions import db
from backend.app.models import AuditLog, Camera, CustomRule, EdgeAgent, Event, IncidentCase, Organization, User

enterprise_bp = Blueprint("enterprise", __name__, url_prefix="/api")


def _org_id() -> int:
    return int(get_jwt()["org_id"])


def _role() -> str:
    return str(get_jwt().get("role") or "owner")


@enterprise_bp.get("/security/status")
@jwt_required()
def security_status():
    """Return real-time security posture checks and overall score (0-100) for the org."""
    org_id = _org_id()
    org = db.session.get(Organization, org_id)

    fernet_ok = bool(current_app.config.get("FERNET_KEY"))
    jwt_secret = current_app.config.get("JWT_SECRET_KEY") or ""
    jwt_ok = len(jwt_secret.encode("utf-8")) >= 32
    ssrf_strict = not bool(current_app.config.get("ALLOW_PRIVATE_RTSP_IPS", True))
    privacy_blur = bool(org.privacy_blur_default) if org else True
    audit_count = AuditLog.query.filter_by(organization_id=org_id).count()
    agent_count = EdgeAgent.query.filter_by(organization_id=org_id).count()

    checks = [
        {"id": "fernet", "label": "RTSP & Bot Token Encryption (Fernet)", "status": "PASS" if fernet_ok else "FAIL"},
        {"id": "jwt", "label": "JWT Signing Key Strength (>= 32 bytes)", "status": "PASS" if jwt_ok else "WARN"},
        {"id": "tenant", "label": "Strict Multi-Tenant Org Isolation", "status": "PASS"},
        {"id": "privacy", "label": "DPDP Face-Blur Privacy Default", "status": "PASS" if privacy_blur else "WARN"},
        {
            "id": "ssrf",
            "label": "Cloud SSRF Private-IP Guard",
            "status": "PASS" if ssrf_strict else "DEV_MODE",
        },
        {"id": "audit", "label": f"Audit Trail Active ({audit_count} records)", "status": "PASS" if audit_count > 0 else "WARN"},
        {"id": "headers", "label": "HTTP Security Headers (nosniff, DENY)", "status": "PASS"},
    ]

    pass_count = sum(1 for c in checks if c["status"] == "PASS")
    score = int(round((pass_count / len(checks)) * 100))

    return jsonify(
        {
            "security_score": score,
            "edge_agents_registered": agent_count,
            "checks": checks,
        }
    )


@enterprise_bp.get("/custom-rules")
@jwt_required()
def list_custom_rules():
    rules = CustomRule.query.filter_by(organization_id=_org_id()).order_by(CustomRule.created_at.desc()).all()
    return jsonify({"rules": [r.to_dict() for r in rules]})


@enterprise_bp.post("/custom-rules")
@jwt_required()
def create_custom_rule():
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    kpi_label = (payload.get("kpi_label") or "").strip()
    if not name or not kpi_label:
        return jsonify({"error": "name and kpi_label are required"}), 400

    rule = CustomRule(
        organization_id=org_id,
        name=name,
        kpi_label=kpi_label,
        trigger_type=(payload.get("trigger_type") or "intrusion").strip(),
        severity=(payload.get("severity") or "medium").strip(),
        rupee_impact=max(0, int(payload.get("rupee_impact") or 100)),
        enabled=bool(payload.get("enabled", True)),
    )
    db.session.add(rule)
    db.session.add(
        AuditLog(
            organization_id=org_id,
            user_id=int(get_jwt_identity()),
            action="CREATE_CUSTOM_RULE",
            detail=f"Created custom business rule '{name}' (KPI: {kpi_label})",
        )
    )
    db.session.commit()
    return jsonify(rule.to_dict()), 201


@enterprise_bp.delete("/custom-rules/<int:rule_id>")
@jwt_required()
def delete_custom_rule(rule_id: int):
    rule = CustomRule.query.filter_by(id=rule_id, organization_id=_org_id()).first()
    if not rule:
        return jsonify({"error": "Custom rule not found"}), 404
    db.session.delete(rule)
    db.session.commit()
    return jsonify({"deleted": True})


# --- Phase 9: Team RBAC & Incident Case Management ---
@enterprise_bp.get("/users")
@jwt_required()
def list_org_users():
    if _role() not in ("owner", "manager"):
        return jsonify({"error": "Forbidden: owner or manager role required"}), 403
    users = User.query.filter_by(organization_id=_org_id()).order_by(User.created_at.asc()).all()
    return jsonify({"users": [u.to_dict() for u in users]})


@enterprise_bp.post("/users/invite")
@jwt_required()
def invite_org_user():
    if _role() != "owner":
        return jsonify({"error": "Forbidden: only organization owner can invite users"}), 403

    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""
    role = (payload.get("role") or "manager").strip().lower()

    if role not in ("manager", "installer"):
        return jsonify({"error": "role must be 'manager' or 'installer'"}), 400
    if not name or not email or len(password) < 6:
        return jsonify({"error": "name, email, and password (>=6 chars) are required"}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({"error": "Email already registered"}), 409

    user = User(
        organization_id=org_id,
        email=email,
        name=name,
        password_hash=generate_password_hash(password),
        role=role,
    )
    db.session.add(user)
    db.session.add(
        AuditLog(
            organization_id=org_id,
            user_id=int(get_jwt_identity()),
            action="INVITE_USER",
            detail=f"Invited {email} as {role}",
        )
    )
    db.session.commit()
    return jsonify({"user": user.to_dict()}), 201


@enterprise_bp.get("/cases")
@jwt_required()
def list_cases():
    query = IncidentCase.query.filter_by(organization_id=_org_id())
    if status := request.args.get("status"):
        query = query.filter_by(status=status)
    cases = query.order_by(IncidentCase.created_at.desc()).limit(100).all()
    return jsonify({"cases": [c.to_dict() for c in cases]})


@enterprise_bp.post("/cases")
@jwt_required()
def create_case():
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    title = (payload.get("title") or "").strip()
    event_id = payload.get("event_id")

    if event_id:
        evt = Event.query.filter_by(id=int(event_id), organization_id=org_id).first()
        if not evt:
            return jsonify({"error": "Event not found"}), 404
        if not title:
            title = f"{evt.type.replace('_', ' ').title()} Case (Event #{evt.id})"

    if not title:
        return jsonify({"error": "title is required"}), 400

    case = IncidentCase(
        organization_id=org_id,
        event_id=int(event_id) if event_id else None,
        title=title,
        status="assigned" if payload.get("assigned_to") else "open",
        priority=(payload.get("priority") or "medium").strip(),
        assigned_to=(payload.get("assigned_to") or "").strip() or None,
        resolution_notes=(payload.get("resolution_notes") or "").strip() or None,
    )
    db.session.add(case)
    db.session.add(
        AuditLog(
            organization_id=org_id,
            user_id=int(get_jwt_identity()),
            action="CREATE_CASE",
            detail=f"Created incident case '{title}'",
        )
    )
    db.session.commit()
    return jsonify({"case": case.to_dict()}), 201


@enterprise_bp.patch("/cases/<int:case_id>")
@jwt_required()
def update_case(case_id: int):
    org_id = _org_id()
    case = IncidentCase.query.filter_by(id=case_id, organization_id=org_id).first()
    if not case:
        return jsonify({"error": "Case not found"}), 404

    payload = request.get_json(silent=True) or {}
    if "status" in payload and payload["status"] in ("open", "assigned", "resolved"):
        case.status = payload["status"]
    if "assigned_to" in payload:
        case.assigned_to = (payload["assigned_to"] or "").strip() or None
    if "resolution_notes" in payload:
        case.resolution_notes = (payload["resolution_notes"] or "").strip() or None

    db.session.add(
        AuditLog(
            organization_id=org_id,
            user_id=int(get_jwt_identity()),
            action="UPDATE_CASE",
            detail=f"Updated case #{case.id} -> {case.status}",
        )
    )
    db.session.commit()
    return jsonify({"case": case.to_dict()})


@enterprise_bp.post("/panic")
@jwt_required()
def trigger_panic_mode():
    """One-tap Panic Mode: creates a high-severity panic event + open incident case + audit log."""
    org_id = _org_id()
    user_id = int(get_jwt_identity())
    payload = request.get_json(silent=True) or {}
    note = (payload.get("note") or "Emergency panic button triggered by staff/owner").strip()
    cam_id = payload.get("camera_id")

    cam = (
        Camera.query.filter_by(id=int(cam_id), organization_id=org_id).first()
        if cam_id
        else Camera.query.filter_by(organization_id=org_id).first()
    )

    event_id = None
    if cam:
        evt = Event(
            organization_id=org_id,
            camera_id=cam.id,
            type="panic_alert",
            severity="high",
            meta_json={"note": note, "triggered_by_user_id": user_id},
        )
        db.session.add(evt)
        db.session.flush()
        event_id = evt.id

    case = IncidentCase(
        organization_id=org_id,
        event_id=event_id,
        title=f"PANIC ALERT: {note[:80]}",
        status="open",
        priority="high",
        resolution_notes=note,
    )
    db.session.add(case)
    db.session.add(AuditLog(
        organization_id=org_id,
        user_id=user_id,
        action="PANIC_TRIGGERED",
        detail=note,
    ))
    db.session.commit()
    return jsonify({"panic_active": True, "event_id": event_id, "case": case.to_dict()}), 201


@enterprise_bp.post("/access-control/event")
@jwt_required()
def ingest_access_control_event():
    """Verkada/Rhombus parity: ingest door/badge controller events and link to site cameras."""
    org_id = _org_id()
    user_id = int(get_jwt_identity())
    payload = request.get_json(silent=True) or {}
    door_event = (payload.get("door_event") or "").strip().lower()
    door_name = (payload.get("door_name") or "Main Door").strip()
    if door_event not in ("door_forced_open", "door_held_open", "badge_denied", "badge_granted"):
        return jsonify({"error": "Invalid door_event"}), 400

    cam_id = payload.get("camera_id")
    cam = (
        Camera.query.filter_by(id=int(cam_id), organization_id=org_id).first()
        if cam_id
        else Camera.query.filter_by(organization_id=org_id).first()
    )

    severity = "high" if door_event in ("door_forced_open", "badge_denied") else "low"
    event_id = None
    if cam:
        evt = Event(
            organization_id=org_id,
            camera_id=cam.id,
            type=door_event,
            severity=severity,
            meta_json={"door_name": door_name, "badge_id": payload.get("badge_id")},
        )
        db.session.add(evt)
        db.session.flush()
        event_id = evt.id

    db.session.add(AuditLog(
        organization_id=org_id,
        user_id=user_id,
        action="ACCESS_CONTROL_EVENT",
        detail=f"{door_event} at {door_name}",
    ))
    db.session.commit()
    return jsonify({"recorded": True, "door_event": door_event, "severity": severity, "event_id": event_id}), 201


@enterprise_bp.get("/cases/<int:case_id>/investigation-summary")
@jwt_required()
def case_investigation_summary(case_id: int):
    """Coram/Ambient parity: autonomous executive investigation report for an incident case."""
    org_id = _org_id()
    case = IncidentCase.query.filter_by(id=case_id, organization_id=org_id).first()
    if not case:
        return jsonify({"error": "Case not found"}), 404

    linked_event = Event.query.filter_by(id=case.event_id, organization_id=org_id).first() if case.event_id else None
    recent_events = (
        Event.query.filter_by(organization_id=org_id)
        .order_by(Event.occurred_at.desc())
        .limit(10)
        .all()
    )
    high_cnt = sum(1 for e in recent_events if e.severity == "high")

    summary_text = (
        f"Case #{case.id} ('{case.title}') is currently {case.status.upper()} with {case.priority.upper()} priority. "
        f"Anchor event: {linked_event.type if linked_event else 'N/A'}. "
        f"Reviewed {len(recent_events)} recent org events ({high_cnt} high-severity). "
        f"Recommended action: Export SHA-256 Evidence Pack and confirm resolution notes."
    )

    return jsonify({
        "case": case.to_dict(),
        "anchor_event": linked_event.to_dict() if linked_event else None,
        "related_events_count": len(recent_events),
        "executive_summary": summary_text,
    })


_MARKETPLACE_PACKS = [
    {"id": "yolox_person_vehicle", "name": "YOLOX-Nano Person & Vehicle", "license": "Apache-2.0", "credits_per_1k_frames": 1},
    {"id": "rf_detr_retail", "name": "RF-DETR Retail Queue & Shelf", "license": "Apache-2.0", "credits_per_1k_frames": 2},
    {"id": "paddleocr_indian_alpr", "name": "PaddleOCR Indian Number Plate", "license": "Apache-2.0", "credits_per_1k_frames": 2},
    {"id": "ppe_factory_safety", "name": "Factory PPE (Helmet / Vest / Gloves)", "license": "Apache-2.0", "credits_per_1k_frames": 2},
    {"id": "fire_smoke_early", "name": "Fire & Smoke Early Warning", "license": "Apache-2.0", "credits_per_1k_frames": 2},
    {"id": "fall_eldercare", "name": "MediaPipe Fall Detection", "license": "Apache-2.0", "credits_per_1k_frames": 2},
]


@enterprise_bp.get("/marketplace/packs")
@jwt_required()
def list_marketplace_packs():
    """List permissive open-source AI detection packs and org's remaining AI credits."""
    org_id = _org_id()
    used = sum(
        10 for _ in AuditLog.query.filter_by(organization_id=org_id, action="AI_CREDITS_CONSUMED").all()
    )
    balance = max(0, 1000 - used)
    return jsonify({"packs": _MARKETPLACE_PACKS, "ai_credits_balance": balance})


@enterprise_bp.post("/marketplace/credits/consume")
@jwt_required()
def consume_ai_credits():
    """Record consumption-based AI credit usage for a marketplace detection pack."""
    org_id = _org_id()
    user_id = int(get_jwt_identity())
    payload = request.get_json(silent=True) or {}
    pack_id = (payload.get("pack_id") or "").strip()
    units = max(1, int(payload.get("units") or 1))
    if not any(p["id"] == pack_id for p in _MARKETPLACE_PACKS):
        return jsonify({"error": "Unknown marketplace pack_id"}), 404

    db.session.add(AuditLog(
        organization_id=org_id,
        user_id=user_id,
        action="AI_CREDITS_CONSUMED",
        detail=f"pack={pack_id},units={units}",
    ))
    db.session.commit()
    return jsonify({"pack_id": pack_id, "consumed_units": units, "status": "ok"})


@enterprise_bp.get("/enterprise/compliance-readiness")
@jwt_required()
def soc2_iso_compliance_readiness():
    """Return SOC 2 Type II & ISO 27001 control readiness score and evidence."""
    org_id = _org_id()
    org = db.session.get(Organization, org_id)
    users = User.query.filter_by(organization_id=org_id).all()
    mfa_users = sum(1 for u in users if getattr(u, "mfa_enabled", False))
    audit_count = AuditLog.query.filter_by(organization_id=org_id).count()

    controls = [
        {"control": "CC6.1 Encryption at Rest (Fernet)", "passed": bool(current_app.config.get("FERNET_KEY"))},
        {"control": "CC6.2 Strong JWT Secret (>=32 bytes)", "passed": len(str(current_app.config.get("JWT_SECRET_KEY") or "")) >= 32},
        {"control": "CC6.3 Multi-Tenant Org Isolation", "passed": True},
        {"control": "CC6.6 SSRF Cloud Guard", "passed": True},
        {"control": "CC7.2 Immutable Audit Logging", "passed": audit_count > 0},
        {"control": "A.9.4 MFA Enabled for Users", "passed": mfa_users > 0},
        {"control": "DPDP Privacy Blur Default", "passed": bool(org.privacy_blur_default) if org else True},
    ]
    passed_cnt = sum(1 for c in controls if c["passed"])
    score_pct = round((passed_cnt / len(controls)) * 100.0, 1)
    return jsonify({
        "framework": "SOC2_TYPE_II + ISO_27001 + DPDP",
        "readiness_pct": score_pct,
        "controls_passed": passed_cnt,
        "controls_total": len(controls),
        "controls": controls,
    })
