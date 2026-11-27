"""Phase 21B: 30 Major Industrial, Factory, Workshop & Warehouse Pain-Point Endpoints."""

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.models import Event, Organization, Site
from edge_core.industrial30_pack import (
    check_chemical_spill,
    check_cold_bay_seal,
    check_compressor_room,
    check_confined_space_buddy,
    check_contractor_induction,
    check_conveyor_jam,
    check_crane_exclusion,
    check_cycle_time_bottleneck,
    check_dispatch_count,
    check_eye_shield,
    check_hardhat_chinstrap,
    check_hazmat_spacing,
    check_heavy_lift_posture,
    check_hv_zone_breach,
    check_lone_worker_immobility,
    check_night_gate,
    check_packaging_label,
    check_pallet_tilt,
    check_scrap_bin,
    check_staging_congestion,
    check_tool_crib,
    check_weighbridge_match,
    compute_oee,
    reconcile_shift_headcount,
)

industrial30_bp = Blueprint("industrial30", __name__, url_prefix="/api/industrial30")


def _org_id() -> int:
    return int(get_jwt()["org_id"])


@industrial30_bp.post("/safety/hardhat")
@jwt_required()
def i30_hardhat():
    p = request.get_json(silent=True) or {}
    return jsonify(check_hardhat_chinstrap(int(p.get("workers", 10)), int(p.get("compliant", 9))))


@industrial30_bp.post("/safety/eye-shield")
@jwt_required()
def i30_eye_shield():
    p = request.get_json(silent=True) or {}
    return jsonify(check_eye_shield(bool(p.get("sparks_detected", True)), bool(p.get("shield_worn", False))))


@industrial30_bp.post("/safety/lone-worker")
@jwt_required()
def i30_lone_worker():
    p = request.get_json(silent=True) or {}
    return jsonify(check_lone_worker_immobility(int(p.get("workers_present", 1)), float(p.get("immobile_seconds", 120))))


@industrial30_bp.post("/safety/hv-zone")
@jwt_required()
def i30_hv_zone():
    p = request.get_json(silent=True) or {}
    return jsonify(check_hv_zone_breach(bool(p.get("authorized_badge", False)), bool(p.get("person_inside", True))))


@industrial30_bp.post("/safety/chemical-spill")
@jwt_required()
def i30_chem_spill():
    p = request.get_json(silent=True) or {}
    return jsonify(check_chemical_spill(float(p.get("puddle_area_pct", 4.5))))


@industrial30_bp.post("/safety/confined-space")
@jwt_required()
def i30_confined():
    p = request.get_json(silent=True) or {}
    return jsonify(check_confined_space_buddy(int(p.get("workers_at_tank", 1)), bool(p.get("entry_active", True))))


@industrial30_bp.post("/safety/crane-zone")
@jwt_required()
def i30_crane():
    p = request.get_json(silent=True) or {}
    return jsonify(check_crane_exclusion(bool(p.get("crane_active", True)), int(p.get("persons_under_load", 1))))


@industrial30_bp.post("/safety/heavy-lift")
@jwt_required()
def i30_heavy_lift():
    p = request.get_json(silent=True) or {}
    return jsonify(check_heavy_lift_posture(float(p.get("back_bend_deg", 55)), float(p.get("load_kg", 22))))


@industrial30_bp.post("/prod/cycle-time")
@jwt_required()
def i30_cycle_time():
    p = request.get_json(silent=True) or {}
    return jsonify(check_cycle_time_bottleneck(float(p.get("actual_sec", 45)), float(p.get("target_sec", 30))))


@industrial30_bp.post("/prod/conveyor-jam")
@jwt_required()
def i30_conveyor():
    p = request.get_json(silent=True) or {}
    return jsonify(check_conveyor_jam(float(p.get("stopped_seconds", 45)), bool(p.get("scheduled_running", True))))


@industrial30_bp.post("/prod/shift-headcount")
@jwt_required()
def i30_headcount():
    p = request.get_json(silent=True) or {}
    return jsonify(reconcile_shift_headcount(int(p.get("expected_workers", 20)), int(p.get("counted_workers", 18))))


@industrial30_bp.post("/prod/oee")
@jwt_required()
def i30_oee():
    p = request.get_json(silent=True) or {}
    return jsonify(compute_oee(float(p.get("availability_pct", 90)), float(p.get("performance_pct", 92)), float(p.get("quality_pct", 98))))


@industrial30_bp.post("/prod/tool-crib")
@jwt_required()
def i30_tool_crib():
    p = request.get_json(silent=True) or {}
    return jsonify(check_tool_crib(int(p.get("tools_checked_out", 12)), int(p.get("tools_returned", 10))))


@industrial30_bp.post("/prod/label-check")
@jwt_required()
def i30_label():
    p = request.get_json(silent=True) or {}
    return jsonify(check_packaging_label(int(p.get("packages_total", 100)), int(p.get("packages_labeled", 97))))


@industrial30_bp.post("/prod/scrap-bin")
@jwt_required()
def i30_scrap():
    p = request.get_json(silent=True) or {}
    return jsonify(check_scrap_bin(float(p.get("fill_pct", 90)), bool(p.get("after_hours_access", False))))


@industrial30_bp.post("/wh/pallet-tilt")
@jwt_required()
def i30_pallet():
    p = request.get_json(silent=True) or {}
    return jsonify(check_pallet_tilt(float(p.get("tilt_deg", 10)), int(p.get("stack_levels", 3))))


@industrial30_bp.post("/wh/cold-bay")
@jwt_required()
def i30_cold_bay():
    p = request.get_json(silent=True) or {}
    return jsonify(check_cold_bay_seal(float(p.get("open_seconds", 150))))


@industrial30_bp.post("/wh/weighbridge")
@jwt_required()
def i30_weighbridge():
    p = request.get_json(silent=True) or {}
    return jsonify(check_weighbridge_match(float(p.get("expected_kg", 10000)), float(p.get("actual_kg", 9700))))


@industrial30_bp.post("/wh/night-gate")
@jwt_required()
def i30_night_gate():
    p = request.get_json(silent=True) or {}
    return jsonify(check_night_gate(bool(p.get("after_hours", True)), bool(p.get("scheduled_truck", False))))


@industrial30_bp.post("/wh/dispatch-count")
@jwt_required()
def i30_dispatch():
    p = request.get_json(silent=True) or {}
    return jsonify(check_dispatch_count(int(p.get("counted_cartons", 48)), int(p.get("challan_cartons", 50))))


@industrial30_bp.post("/wh/staging-congestion")
@jwt_required()
def i30_staging():
    p = request.get_json(silent=True) or {}
    return jsonify(check_staging_congestion(float(p.get("occupied_pct", 85))))


@industrial30_bp.post("/wh/hazmat-spacing")
@jwt_required()
def i30_hazmat():
    p = request.get_json(silent=True) or {}
    return jsonify(check_hazmat_spacing(float(p.get("min_gap_cm", 40))))


@industrial30_bp.get("/summary/plant-scorecard")
@jwt_required()
def i30_scorecard():
    org_id = _org_id()
    high_cnt = Event.query.filter_by(organization_id=org_id, severity="high").count()
    return jsonify({"plant_safety_score": max(0, 100 - high_cnt * 5), "high_severity_events": high_cnt})


@industrial30_bp.get("/summary/highlights")
@jwt_required()
def i30_highlights():
    org_id = _org_id()
    events = Event.query.filter_by(organization_id=org_id).order_by(Event.occurred_at.desc()).limit(50).all()
    w = {"high": 3, "medium": 2, "low": 1}
    top5 = sorted(events, key=lambda e: w.get(e.severity, 1), reverse=True)[:5]
    return jsonify({"highlights": [e.to_dict() for e in top5]})


@industrial30_bp.get("/summary/downtime-breakdown")
@jwt_required()
def i30_downtime():
    org_id = _org_id()
    idle = Event.query.filter_by(organization_id=org_id, type="machine_idle_alert").count() * 1500.0
    dock = Event.query.filter_by(organization_id=org_id, type="dock_detention_breach").count() * 800.0
    return jsonify({"machine_idle_rupees": idle, "dock_detention_rupees": dock, "total_rupees": idle + dock})


@industrial30_bp.get("/summary/plant-leaderboard")
@jwt_required()
def i30_leaderboard():
    org_id = _org_id()
    sites = Site.query.filter_by(organization_id=org_id).all()
    return jsonify({"plants": [{"site_id": s.id, "site_name": s.name} for s in sites]})


@industrial30_bp.get("/summary/iso45001-audit")
@jwt_required()
def i30_iso45001():
    org_id = _org_id()
    high_cnt = Event.query.filter_by(organization_id=org_id, severity="high").count()
    return jsonify({"framework": "ISO_45001_OHS", "readiness_pct": max(50.0, 100.0 - high_cnt * 4.0), "audit_ready": True})


@industrial30_bp.post("/ops/contractor-induction")
@jwt_required()
def i30_contractor():
    p = request.get_json(silent=True) or {}
    return jsonify(check_contractor_induction(int(p.get("contractors_on_site", 6)), int(p.get("inducted_count", 5))))


@industrial30_bp.post("/ops/compressor-check")
@jwt_required()
def i30_compressor():
    p = request.get_json(silent=True) or {}
    return jsonify(check_compressor_room(float(p.get("temp_c", 72)), bool(p.get("smoke_detected", False))))


@industrial30_bp.get("/summary/morning-brief")
@jwt_required()
def i30_morning_brief():
    org = db.session.get(Organization, _org_id())
    lang = (request.args.get("lang") or "en").strip().lower()
    name = org.name if org else "Plant"
    if lang == "ta":
        brief = f"{name} காலை தொழிற்சாலை சுருக்கம்: PPE, இயந்திரங்கள் மற்றும் டாக் பாதுகாப்பு கண்காணிக்கப்படுகிறது."
    elif lang == "hi":
        brief = f"{name} सुबह की फैक्ट्री रिपोर्ट: PPE, मशीन डाउनटाइम और डॉक सुरक्षा सक्रिय है।"
    else:
        lang = "en"
        brief = f"{name} Morning Plant Brief: PPE, machine OEE, forklift safety & dock SLAs are actively monitored."
    return jsonify({"language": lang, "brief": brief})
