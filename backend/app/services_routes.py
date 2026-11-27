"""Phase 22: Clinics, Schools, Societies, Petrol Pumps, Salons/Gyms & Hotels Endpoints."""

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.models import Camera, Event, Organization
from edge_core.services_ops import (
    analyze_empty_hour_offers,
    check_clinic_wait_and_pharmacy,
    check_hotel_corridor_and_vip,
    check_petrol_forecourt_safety,
    check_school_curfew_and_gate,
    check_society_gate_tailgating,
)

services_bp = Blueprint("services", __name__, url_prefix="/api/services")


def _org_id() -> int:
    return int(get_jwt()["org_id"])


def _log_if_needed(org_id: int, event_type: str, severity: str, meta: dict) -> int | None:
    if severity == "low":
        return None
    cam = Camera.query.filter_by(organization_id=org_id).first()
    if not cam:
        return None
    evt = Event(organization_id=org_id, camera_id=cam.id, type=event_type, severity=severity, meta_json=meta)
    db.session.add(evt)
    db.session.commit()
    return evt.id


@services_bp.get("/command-center")
@jwt_required()
def services_command_center():
    org_id = _org_id()
    sector = (request.args.get("sector") or "clinic").strip().lower()
    lang = (request.args.get("lang") or "en").strip().lower()
    org = db.session.get(Organization, org_id)
    cams = Camera.query.filter_by(organization_id=org_id).all()
    events = Event.query.filter_by(organization_id=org_id).order_by(Event.occurred_at.desc()).limit(100).all()
    high_cnt = sum(1 for e in events if e.severity == "high")

    name = org.name if org else "Campus"
    if lang == "ta":
        summary = f"🏢 {name} ({sector}): {len(cams)} கேமராக்கள், {high_cnt} அவசர எச்சரிக்கைகள்."
    elif lang == "hi":
        summary = f"🏢 {name} ({sector}): {len(cams)} कैमरे, {high_cnt} गंभीर अलर्ट।"
    else:
        summary = f"🏢 {name} ({sector}): {len(cams)} cameras monitored, {high_cnt} high-severity alerts."

    return jsonify({
        "sector": sector,
        "cameras_total": len(cams),
        "cameras_online": sum(1 for c in cams if c.status == "online"),
        "events_count": len(events),
        "high_severity_alerts": high_cnt,
        "summary": summary,
    })


@services_bp.post("/clinic/wait-check")
@jwt_required()
def clinic_wait_check():
    org_id = _org_id()
    p = request.get_json(silent=True) or {}
    res = check_clinic_wait_and_pharmacy(
        waiting_patients=int(p.get("waiting_patients", 8)),
        avg_wait_minutes=float(p.get("avg_wait_minutes", 22.0)),
        pharmacy_after_hours_entry=bool(p.get("pharmacy_after_hours_entry", False)),
    )
    eid = _log_if_needed(org_id, "clinic_wait_or_pharmacy_alert", res["severity"], res)
    if eid:
        res["event_id"] = eid
    return jsonify(res)


@services_bp.post("/school/curfew-check")
@jwt_required()
def school_curfew_check():
    org_id = _org_id()
    p = request.get_json(silent=True) or {}
    res = check_school_curfew_and_gate(
        after_curfew_entries=int(p.get("after_curfew_entries", 1)),
        gate_crowd_count=int(p.get("gate_crowd_count", 15)),
        minors_blur_active=bool(p.get("minors_blur_active", True)),
    )
    eid = _log_if_needed(org_id, "school_curfew_alert", res["severity"], res)
    if eid:
        res["event_id"] = eid
    return jsonify(res)


@services_bp.post("/society/gate-tailgating")
@jwt_required()
def society_gate_tailgating():
    org_id = _org_id()
    p = request.get_json(silent=True) or {}
    res = check_society_gate_tailgating(
        vehicles_passed=int(p.get("vehicles_passed", 3)),
        barrier_opens=int(p.get("barrier_opens", 2)),
        no_parking_violations=int(p.get("no_parking_violations", 1)),
    )
    eid = _log_if_needed(org_id, "society_tailgating_alert", res["severity"], res)
    if eid:
        res["event_id"] = eid
    return jsonify(res)


@services_bp.post("/petrol/forecourt-check")
@jwt_required()
def petrol_forecourt_check():
    org_id = _org_id()
    p = request.get_json(silent=True) or {}
    res = check_petrol_forecourt_safety(
        vehicle_exited_without_bill=bool(p.get("vehicle_exited_without_bill", True)),
        flame_or_smoking_near_pump=bool(p.get("flame_or_smoking_near_pump", False)),
        avg_bay_minutes=float(p.get("avg_bay_minutes", 4.5)),
    )
    eid = _log_if_needed(org_id, "petrol_forecourt_alert", res["severity"], res)
    if eid:
        res["event_id"] = eid
    return jsonify(res)


@services_bp.post("/salon/empty-hour-map")
@jwt_required()
def salon_empty_hour_map():
    p = request.get_json(silent=True) or {}
    raw = p.get("hourly_occupancy_pct") or {"11": 15, "14": 18, "18": 85}
    occ = {int(k): float(v) for k, v in raw.items()}
    return jsonify(analyze_empty_hour_offers(occ))


@services_bp.post("/hotel/lobby-check")
@jwt_required()
def hotel_lobby_check():
    org_id = _org_id()
    p = request.get_json(silent=True) or {}
    res = check_hotel_corridor_and_vip(
        checkin_wait_minutes=float(p.get("checkin_wait_minutes", 10.0)),
        fire_exit_blocked=bool(p.get("fire_exit_blocked", False)),
        staff_zone_breach=bool(p.get("staff_zone_breach", False)),
    )
    eid = _log_if_needed(org_id, "hotel_ops_alert", res["severity"], res)
    if eid:
        res["event_id"] = eid
    return jsonify(res)
