"""Phase 21: Factory, Workshop & Warehouse Endpoints (PPE, Downtime, Forklift, Dock Detention, Fire-Exit, Audit)."""

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.validation import need, optional_float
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
    """Camera the reading came from. No camera given -> no event is attached to a guessed camera."""
    if not cam_id:
        return None
    cam = Camera.query.filter_by(id=int(cam_id), organization_id=org_id).first()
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
    # Only owner-costed idle events carry a rupee value; nothing is assumed.
    costed = [(e.meta_json or {}).get("estimated_downtime_rupees") for e in events if e.type == "machine_idle_alert"]
    costed = [float(v) for v in costed if v is not None]
    downtime_rs = round(sum(costed), 2) if costed else None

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
        workers_checked=need(p, "workers_checked", int),
        helmet_ok=need(p, "helmet_ok", int),
        vest_ok=need(p, "vest_ok", int),
        gloves_ok=need(p, "gloves_ok", int),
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
        idle_minutes=need(p, "idle_minutes", float),
        shift_minutes=float(p.get("shift_minutes", 480.0)),
        cost_per_idle_hour_rupees=optional_float(p, "cost_per_idle_hour_rupees"),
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
    fx, fy = need(p, "forklift_xy")
    peds = [tuple(pt) for pt in need(p, "pedestrians_xy")]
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
        truck_wait_minutes=[float(x) for x in need(p, "truck_wait_minutes")],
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
    res = check_fire_exit_clear(need(p, "obstruction_pct", float))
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
    # Facts only: no invented score. No verdict until at least one event has been recorded.
    verdict = None if not events else ("ACTION_REQUIRED" if high_cnt else "NO_HIGH_RISK_EVENTS")
    return jsonify({
        "organization_name": org.name if org else "Plant",
        "events_checked": len(events),
        "verdict": verdict,
        "high_risk_events": high_cnt,
        "highlights": [e.to_dict() for e in events[:5]],
    })
