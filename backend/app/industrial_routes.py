"""Phase 21: Factory, Workshop & Warehouse Endpoints (PPE, Downtime, Forklift, Dock Detention, Fire-Exit, Audit)."""

from datetime import timedelta
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.models import Camera, Event, Organization
from edge_core.industrial_ops import (
    analyze_dock_detention,
    analyze_machine_downtime,
    build_industrial_summary_card,
    check_fire_exit_clear,
    check_forklift_proximity,
    evaluate_factory_ppe_compliance,
)

industrial_bp = Blueprint("industrial", __name__, url_prefix="/api/industrial")


def _org_id() -> int:
    return int(get_jwt()["org_id"])


def _default_cam_id(org_id: int, cam_id=None):
    if cam_id:
        cam = Camera.query.filter_by(id=int(cam_id), organization_id=org_id).first()
        return cam.id if cam else None
    cam = Camera.query.filter_by(organization_id=org_id).first()
    return cam.id if cam else None


@industrial_bp.get("/command-center")
@jwt_required()
def industrial_command_center():
    org_id = _org_id()
    lang = (request.args.get("lang") or "en").strip().lower()
    org = db.session.get(Organization, org_id)
    cams = Camera.query.filter_by(organization_id=org_id).all()
    events = Event.query.filter_by(organization_id=org_id).order_by(Event.occurred_at.desc()).limit(200).all()

    ppe_v = sum(1 for e in events if e.type in ("ppe_violation", "ppe_missing"))
    near_m = sum(1 for e in events if e.type == "forklift_near_miss")
    dock_b = sum(1 for e in events if e.type == "dock_detention_breach")
    exit_b = sum(1 for e in events if e.type == "fire_exit_blocked")
    idle_alerts = sum(1 for e in events if e.type == "machine_idle_alert")
    downtime_rs = round(idle_alerts * 1500.0, 2)

    actions = []
    if exit_b > 0:
        actions.append(f"URGENT: Clear {exit_b} blocked fire exit(s) immediately.")
    if near_m > 0:
        actions.append(f"Review {near_m} forklift-pedestrian near-miss clip(s) and brief floor team.")
    if ppe_v > 0:
        actions.append(f"Enforce helmet/vest/gloves SOP ({ppe_v} PPE violation(s) logged).")
    if not actions:
        actions.append("Factory floor & loading dock operating safely today.")

    card = build_industrial_summary_card(
        org_name=org.name if org else "Plant",
        ppe_violations=ppe_v,
        near_misses=near_m,
        dock_breaches=dock_b,
        downtime_rupees=downtime_rs,
        lang=lang,
    )
    return jsonify({
        "cameras_total": len(cams),
        "cameras_online": sum(1 for c in cams if c.status == "online"),
        "ppe_violations": ppe_v,
        "forklift_near_misses": near_m,
        "dock_detention_breaches": dock_b,
        "fire_exit_blocked": exit_b,
        "idle_downtime_rupees": downtime_rs,
        "recommended_actions": actions[:3],
        "whatsapp_summary": card,
    })


@industrial_bp.post("/ppe-audit")
@jwt_required()
def industrial_ppe_audit():
    org_id = _org_id()
    p = request.get_json(silent=True) or {}
    res = evaluate_factory_ppe_compliance(
        workers_checked=int(p.get("workers_checked", 10)),
        helmet_ok=int(p.get("helmet_ok", 9)),
        vest_ok=int(p.get("vest_ok", 8)),
        gloves_ok=int(p.get("gloves_ok", 7)),
    )
    cid = _default_cam_id(org_id, p.get("camera_id"))
    if res["violations_count"] > 0 and cid:
        evt = Event(organization_id=org_id, camera_id=cid, type="ppe_violation", severity=res["severity"], meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@industrial_bp.post("/machine-downtime")
@jwt_required()
def industrial_machine_downtime():
    org_id = _org_id()
    p = request.get_json(silent=True) or {}
    res = analyze_machine_downtime(
        idle_minutes=float(p.get("idle_minutes", 60.0)),
        shift_minutes=float(p.get("shift_minutes", 480.0)),
        cost_per_idle_hour_rupees=float(p.get("cost_per_idle_hour_rupees", 1500.0)),
    )
    cid = _default_cam_id(org_id, p.get("camera_id"))
    if res["alert_triggered"] and cid:
        evt = Event(organization_id=org_id, camera_id=cid, type="machine_idle_alert", severity="medium", meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@industrial_bp.post("/forklift-proximity")
@jwt_required()
def industrial_forklift_proximity():
    org_id = _org_id()
    p = request.get_json(silent=True) or {}
    fx, fy = p.get("forklift_xy") or [0.5, 0.5]
    peds = [tuple(pt) for pt in (p.get("pedestrians_xy") or [[0.55, 0.52]])]
    res = check_forklift_proximity((float(fx), float(fy)), [(float(a), float(b)) for a, b in peds])
    cid = _default_cam_id(org_id, p.get("camera_id"))
    if res["near_miss_detected"] and cid:
        evt = Event(organization_id=org_id, camera_id=cid, type="forklift_near_miss", severity="high", meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@industrial_bp.post("/dock-detention")
@jwt_required()
def industrial_dock_detention():
    org_id = _org_id()
    p = request.get_json(silent=True) or {}
    res = analyze_dock_detention(
        truck_wait_minutes=[float(x) for x in (p.get("truck_wait_minutes") or [30, 75])],
        sla_minutes=float(p.get("sla_minutes", 45.0)),
    )
    cid = _default_cam_id(org_id, p.get("camera_id"))
    if res["detention_breaches"] > 0 and cid:
        evt = Event(organization_id=org_id, camera_id=cid, type="dock_detention_breach", severity="medium", meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@industrial_bp.post("/fire-exit-check")
@jwt_required()
def industrial_fire_exit_check():
    org_id = _org_id()
    p = request.get_json(silent=True) or {}
    res = check_fire_exit_clear(float(p.get("obstruction_pct", 25.0)))
    cid = _default_cam_id(org_id, p.get("camera_id"))
    if res["fire_exit_blocked"] and cid:
        evt = Event(organization_id=org_id, camera_id=cid, type="fire_exit_blocked", severity="high", meta_json=res)
        db.session.add(evt)
        db.session.commit()
        res["event_id"] = evt.id
    return jsonify(res)


@industrial_bp.get("/safety-audit-pack")
@jwt_required()
def industrial_safety_audit_pack():
    org_id = _org_id()
    org = db.session.get(Organization, org_id)
    events = Event.query.filter_by(organization_id=org_id).order_by(Event.occurred_at.desc()).limit(100).all()
    high_cnt = sum(1 for e in events if e.severity == "high")
    score = max(0, 100 - high_cnt * 10)
    return jsonify({
        "organization_name": org.name if org else "Plant",
        "safety_audit_score": score,
        "verdict": "PASS" if score >= 80 else "ACTION_REQUIRED",
        "high_risk_events": high_cnt,
        "highlights": [e.to_dict() for e in events[:5]],
    })
