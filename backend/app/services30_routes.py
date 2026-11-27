"""Phase 22B: 30 Major Endpoints for Business #4 (Clinics, Schools, Societies, Petrol Pumps, Salons, Hotels)."""

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.models import Event, Organization
from edge_core.services30_pack import (
    check_air_bay_queue,
    check_ambulance_bay,
    check_bus_boarding,
    check_cash_cabin,
    check_class_occupancy,
    check_clinic_hygiene,
    check_common_area,
    check_corridor_cart,
    check_corridor_clear,
    check_delivery_hold,
    check_dispenser_tamper,
    check_equipment_bottleneck,
    check_ev_parking_overstay,
    check_guard_presence,
    check_hostel_curfew,
    check_icu_access,
    check_lab_access,
    check_locker_watch,
    check_perimeter_jump,
    check_playground_crowd_spike,
    check_pool_safety,
    check_staff_coverage,
    check_station_reset,
    check_tanker_safety,
    check_terrace_motion,
    check_test_drive_log,
    check_triage_crowd,
    check_valet_wait,
)

services30_bp = Blueprint("services30", __name__, url_prefix="/api/services30")


def _org_id() -> int:
    return int(get_jwt()["org_id"])


@services30_bp.post("/clinic/triage-crowd")
@jwt_required()
def s30_triage():
    p = request.get_json(silent=True) or {}
    return jsonify(check_triage_crowd(int(p.get("patients", 12)), int(p.get("capacity", 10))))


@services30_bp.post("/clinic/icu-access")
@jwt_required()
def s30_icu():
    p = request.get_json(silent=True) or {}
    return jsonify(check_icu_access(bool(p.get("authorized_badge", False)), bool(p.get("entered", True))))


@services30_bp.post("/clinic/corridor-clear")
@jwt_required()
def s30_corridor():
    p = request.get_json(silent=True) or {}
    return jsonify(check_corridor_clear(float(p.get("blocked_pct", 25))))


@services30_bp.post("/clinic/ambulance-bay")
@jwt_required()
def s30_ambulance():
    p = request.get_json(silent=True) or {}
    return jsonify(check_ambulance_bay(int(p.get("parked_non_ambulance", 1))))


@services30_bp.post("/clinic/hygiene-check")
@jwt_required()
def s30_clinic_hygiene():
    p = request.get_json(silent=True) or {}
    return jsonify(check_clinic_hygiene(float(p.get("mask_pct", 95)), bool(p.get("sanitizer_used", True))))


@services30_bp.post("/school/perimeter-jump")
@jwt_required()
def s30_perim():
    p = request.get_json(silent=True) or {}
    return jsonify(check_perimeter_jump(bool(p.get("fence_zone_crossed", True)), bool(p.get("after_hours", True))))


@services30_bp.post("/school/bus-boarding")
@jwt_required()
def s30_bus():
    p = request.get_json(silent=True) or {}
    return jsonify(check_bus_boarding(int(p.get("boarded", 28)), int(p.get("expected", 30))))


@services30_bp.post("/school/lab-access")
@jwt_required()
def s30_lab():
    p = request.get_json(silent=True) or {}
    return jsonify(check_lab_access(bool(p.get("unlocked_after_hours", True)), int(p.get("persons", 1))))


@services30_bp.post("/school/hostel-curfew")
@jwt_required()
def s30_hostel():
    p = request.get_json(silent=True) or {}
    return jsonify(check_hostel_curfew(int(p.get("late_entries", 2))))


@services30_bp.post("/school/crowd-spike")
@jwt_required()
def s30_crowd_spike():
    p = request.get_json(silent=True) or {}
    return jsonify(check_playground_crowd_spike(int(p.get("density_count", 25))))


@services30_bp.post("/society/guard-presence")
@jwt_required()
def s30_guard():
    p = request.get_json(silent=True) or {}
    return jsonify(check_guard_presence(bool(p.get("guard_present", False)), bool(p.get("night_shift", True))))


@services30_bp.post("/society/terrace-motion")
@jwt_required()
def s30_terrace():
    p = request.get_json(silent=True) or {}
    return jsonify(check_terrace_motion(bool(p.get("after_hours", True)), bool(p.get("motion_detected", True))))


@services30_bp.post("/society/ev-parking")
@jwt_required()
def s30_ev():
    p = request.get_json(silent=True) or {}
    return jsonify(check_ev_parking_overstay(float(p.get("parked_minutes", 150))))


@services30_bp.post("/society/delivery-hold")
@jwt_required()
def s30_deliv():
    p = request.get_json(silent=True) or {}
    return jsonify(check_delivery_hold(float(p.get("wait_minutes", 20))))


@services30_bp.post("/society/common-area")
@jwt_required()
def s30_common():
    p = request.get_json(silent=True) or {}
    return jsonify(check_common_area(bool(p.get("lights_on_empty", True)), bool(p.get("clutter_detected", False))))


@services30_bp.post("/petrol/tanker-safety")
@jwt_required()
def s30_tanker():
    p = request.get_json(silent=True) or {}
    return jsonify(check_tanker_safety(bool(p.get("cones_placed", True)), bool(p.get("grounding_cable_attached", False))))


@services30_bp.post("/petrol/cash-cabin")
@jwt_required()
def s30_cash_cabin():
    p = request.get_json(silent=True) or {}
    return jsonify(check_cash_cabin(bool(p.get("night_locked", True)), int(p.get("staff_count", 1))))


@services30_bp.post("/petrol/dispenser-tamper")
@jwt_required()
def s30_dispenser():
    p = request.get_json(silent=True) or {}
    return jsonify(check_dispenser_tamper(bool(p.get("after_hours", True)), bool(p.get("person_at_nozzle", True))))


@services30_bp.post("/petrol/air-bay-queue")
@jwt_required()
def s30_air_bay():
    p = request.get_json(silent=True) or {}
    return jsonify(check_air_bay_queue(int(p.get("waiting_vehicles", 5))))


@services30_bp.post("/petrol/test-drive-log")
@jwt_required()
def s30_test_drive():
    p = request.get_json(silent=True) or {}
    return jsonify(check_test_drive_log(bool(p.get("vehicle_exited", True)), bool(p.get("gate_pass_logged", False))))


@services30_bp.post("/salon/equipment-bottleneck")
@jwt_required()
def s30_equip():
    p = request.get_json(silent=True) or {}
    return jsonify(check_equipment_bottleneck(int(p.get("waiters_count", 4))))


@services30_bp.post("/salon/staff-coverage")
@jwt_required()
def s30_staff_cov():
    p = request.get_json(silent=True) or {}
    return jsonify(check_staff_coverage(int(p.get("clients", 15)), int(p.get("staff", 2))))


@services30_bp.post("/salon/locker-watch")
@jwt_required()
def s30_locker():
    p = request.get_json(silent=True) or {}
    return jsonify(check_locker_watch(float(p.get("unattended_bag_min", 12)), bool(p.get("tailgating", False))))


@services30_bp.post("/salon/class-occupancy")
@jwt_required()
def s30_class_occ():
    p = request.get_json(silent=True) or {}
    return jsonify(check_class_occupancy(int(p.get("present", 40)), int(p.get("capacity", 50))))


@services30_bp.post("/salon/station-reset")
@jwt_required()
def s30_station():
    p = request.get_json(silent=True) or {}
    return jsonify(check_station_reset(float(p.get("reset_minutes", 7))))


@services30_bp.post("/hotel/pool-safety")
@jwt_required()
def s30_pool():
    p = request.get_json(silent=True) or {}
    return jsonify(check_pool_safety(bool(p.get("night_closed", True)), bool(p.get("person_in_pool_zone", True))))


@services30_bp.post("/hotel/corridor-cart")
@jwt_required()
def s30_cart():
    p = request.get_json(silent=True) or {}
    return jsonify(check_corridor_cart(float(p.get("blocked_minutes", 25))))


@services30_bp.post("/hotel/valet-wait")
@jwt_required()
def s30_valet():
    p = request.get_json(silent=True) or {}
    return jsonify(check_valet_wait(float(p.get("wait_minutes", 10))))


@services30_bp.get("/summary/highlights")
@jwt_required()
def s30_highlights():
    org_id = _org_id()
    events = Event.query.filter_by(organization_id=org_id).order_by(Event.occurred_at.desc()).limit(50).all()
    w = {"high": 3, "medium": 2, "low": 1}
    top5 = sorted(events, key=lambda e: w.get(e.severity, 1), reverse=True)[:5]
    return jsonify({"highlights": [e.to_dict() for e in top5], "compliance_score": max(60, 100 - len(top5) * 4)})


@services30_bp.get("/summary/morning-brief")
@jwt_required()
def s30_morning_brief():
    org = db.session.get(Organization, _org_id())
    lang = (request.args.get("lang") or "en").strip().lower()
    name = org.name if org else "Campus"
    if lang == "ta":
        brief = f"{name} காலை சுருக்கம்: அனைத்து வளாக கேமராக்களும் பாதுகாப்பாக கண்காணிக்கப்படுகின்றன."
    elif lang == "hi":
        brief = f"{name} सुबह की रिपोर्ट: सभी कैंपस और सेवा कैमरे सक्रिय हैं।"
    else:
        lang = "en"
        brief = f"{name} Morning Brief: All service, campus, gate & safety zones are actively monitored."
    return jsonify({"language": lang, "brief": brief})
