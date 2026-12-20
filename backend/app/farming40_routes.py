"""Phase 23: Business 5 (Smart Farming & Agri-Ops) — 40 Feature Blueprint."""

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.models import Camera, Event, Organization, Site
from edge_core.farming40_pack import (
    build_farming_highlights,
    build_farming_morning_brief,
    build_multi_plot_leaderboard,
    check_barn_ventilation_fan,
    check_bird_flock_scare,
    check_borewell_pump,
    check_boundary_gate_tamper,
    check_calving_distress,
    check_canal_drip_overflow,
    check_cattle_headcount,
    check_chemical_store_lock,
    check_cold_storage_door,
    check_crop_theft_night,
    check_egg_tray_count,
    check_feed_trough,
    check_field_fire_smoke,
    check_generator_fuel_tamper,
    check_grain_silo_leak,
    check_greenhouse_tear,
    check_harvester_downtime,
    check_labor_attendance,
    check_livestock_immobility,
    check_mandi_dispatch_seal,
    check_milk_can_tamper,
    check_milking_hygiene,
    check_nursery_shading,
    check_orchard_frost_watch,
    check_packhouse_grading,
    check_poultry_huddle,
    check_predator_coop,
    check_rodent_godown,
    check_solar_panel_watch,
    check_sprayer_ppe,
    check_stray_cattle_fence,
    check_tractor_checkout,
    check_tractor_fuel_pilferage,
    check_weighbridge_harvest,
    check_well_pit_guard,
    check_wild_animal_perimeter,
    compute_farm_protection_score,
)

farming40_bp = Blueprint("farming40", __name__, url_prefix="/api/farming40")


def _org_id() -> int:
    return int(get_jwt()["org_id"])


@farming40_bp.get("/command-center")
@jwt_required()
def farming_command_center():
    org_id = _org_id()
    lang = request.args.get("lang", "en")
    org = db.session.get(Organization, org_id)
    cams = Camera.query.filter_by(organization_id=org_id).all()
    online = sum(1 for c in cams if c.status == "online")
    events_24h = Event.query.filter_by(organization_id=org_id).count()
    brief = build_farming_morning_brief(org.name if org else "Smart Farm", lang, events_24h)
    score = compute_farm_protection_score(events_24h, events_24h)
    return jsonify({
        "cameras_total": len(cams),
        "cameras_online": online,
        "events_24h": events_24h,
        "protection_score": score["protection_score"],
        "verdict": score["verdict"],
        "morning_brief": brief["brief"],
        "language": lang,
        "features_count": 40,
    })


# --- Group 1: Crop & Field Perimeter (10) ---
@farming40_bp.post("/crop/wild-animal")
@jwt_required()
def f40_wild_animal():
    p = request.get_json(silent=True) or {}
    return jsonify(check_wild_animal_perimeter(str(p.get("species", "wild_boar")), int(p.get("count", 2)), bool(p.get("deterrent_triggered", True))))


@farming40_bp.post("/crop/stray-cattle")
@jwt_required()
def f40_stray_cattle():
    p = request.get_json(silent=True) or {}
    return jsonify(check_stray_cattle_fence(int(p.get("breach_count", 1)), float(p.get("gate_open_minutes", 8.0))))


@farming40_bp.post("/crop/theft-night")
@jwt_required()
def f40_crop_theft():
    p = request.get_json(silent=True) or {}
    return jsonify(check_crop_theft_night(bool(p.get("off_hours", True)), int(p.get("unauthorized_persons", 1)), int(p.get("sacks_moved", 3))))


@farming40_bp.post("/crop/fire-smoke")
@jwt_required()
def f40_fire_smoke():
    p = request.get_json(silent=True) or {}
    return jsonify(check_field_fire_smoke(float(p.get("smoke_confidence", 0.88)), str(p.get("zone", "Haystack Yard"))))


@farming40_bp.post("/crop/bird-flock")
@jwt_required()
def f40_bird_flock():
    p = request.get_json(silent=True) or {}
    return jsonify(check_bird_flock_scare(int(p.get("flock_size", 25)), bool(p.get("ultrasonic_scare_on", True))))


@farming40_bp.post("/crop/greenhouse-tear")
@jwt_required()
def f40_greenhouse():
    p = request.get_json(silent=True) or {}
    return jsonify(check_greenhouse_tear(bool(p.get("tear_detected", True)), float(p.get("door_open_minutes", 14.0))))


@farming40_bp.post("/crop/nursery-shading")
@jwt_required()
def f40_nursery_shading():
    p = request.get_json(silent=True) or {}
    return jsonify(check_nursery_shading(bool(p.get("sun_lux_high", True)), bool(p.get("shade_net_deployed", False))))


@farming40_bp.post("/crop/orchard-frost")
@jwt_required()
def f40_orchard_frost():
    p = request.get_json(silent=True) or {}
    return jsonify(check_orchard_frost_watch(float(p.get("ambient_temp_c", 3.2)), bool(p.get("fog_detected", True))))


@farming40_bp.post("/crop/gate-tamper")
@jwt_required()
def f40_gate_tamper():
    p = request.get_json(silent=True) or {}
    return jsonify(check_boundary_gate_tamper(bool(p.get("tamper_detected", True)), str(p.get("unknown_plate", "TN38XY9012"))))


@farming40_bp.post("/crop/solar-watch")
@jwt_required()
def f40_solar_watch():
    p = request.get_json(silent=True) or {}
    return jsonify(check_solar_panel_watch(bool(p.get("night_motion", True)), bool(p.get("inverter_door_open", False))))


# --- Group 2: Livestock, Dairy & Poultry (10) ---
@farming40_bp.post("/livestock/cattle-headcount")
@jwt_required()
def f40_cattle_headcount():
    p = request.get_json(silent=True) or {}
    return jsonify(check_cattle_headcount(int(p.get("expected", 42)), int(p.get("detected", 40))))


@farming40_bp.post("/livestock/calving-distress")
@jwt_required()
def f40_calving():
    p = request.get_json(silent=True) or {}
    return jsonify(check_calving_distress(float(p.get("lying_minutes", 95.0)), float(p.get("restlessness_score", 0.82))))


@farming40_bp.post("/livestock/milking-hygiene")
@jwt_required()
def f40_milking_hygiene():
    p = request.get_json(silent=True) or {}
    return jsonify(check_milking_hygiene(bool(p.get("udder_washed", True)), bool(p.get("gloves_worn", False))))


@farming40_bp.post("/livestock/poultry-huddle")
@jwt_required()
def f40_poultry_huddle():
    p = request.get_json(silent=True) or {}
    return jsonify(check_poultry_huddle(float(p.get("cluster_density", 0.86)), str(p.get("shed", "Broiler Shed 2"))))


@farming40_bp.post("/livestock/feed-trough")
@jwt_required()
def f40_feed_trough():
    p = request.get_json(silent=True) or {}
    return jsonify(check_feed_trough(float(p.get("fill_pct", 12.0)), bool(p.get("waterer_dry", True))))


@farming40_bp.post("/livestock/predator-coop")
@jwt_required()
def f40_predator_coop():
    p = request.get_json(silent=True) or {}
    return jsonify(check_predator_coop(str(p.get("predator_type", "stray_dog")), bool(p.get("night_detected", True))))


@farming40_bp.post("/livestock/milk-can-tamper")
@jwt_required()
def f40_milk_can():
    p = request.get_json(silent=True) or {}
    return jsonify(check_milk_can_tamper(bool(p.get("lid_opened_unauthorized", True)), str(p.get("bay", "Collection Bay A"))))


@farming40_bp.post("/livestock/barn-fan")
@jwt_required()
def f40_barn_fan():
    p = request.get_json(silent=True) or {}
    return jsonify(check_barn_ventilation_fan(bool(p.get("fan_rpm_zero", True)), float(p.get("shed_temp_c", 34.5))))


@farming40_bp.post("/livestock/immobility")
@jwt_required()
def f40_immobility():
    p = request.get_json(silent=True) or {}
    return jsonify(check_livestock_immobility(str(p.get("animal_id", "COW-14")), float(p.get("immobile_minutes", 130.0))))


@farming40_bp.post("/livestock/egg-count")
@jwt_required()
def f40_egg_count():
    p = request.get_json(silent=True) or {}
    return jsonify(check_egg_tray_count(int(p.get("counted_trays", 148)), int(p.get("expected_trays", 150))))


# --- Group 3: Storage, Cold-Chain & Irrigation (10) ---
@farming40_bp.post("/storage/cold-door")
@jwt_required()
def f40_cold_door():
    p = request.get_json(silent=True) or {}
    return jsonify(check_cold_storage_door(float(p.get("open_minutes", 9.5)), float(p.get("room_temp_c", 7.8))))


@farming40_bp.post("/storage/silo-leak")
@jwt_required()
def f40_silo_leak():
    p = request.get_json(silent=True) or {}
    return jsonify(check_grain_silo_leak(bool(p.get("wet_patch_detected", True)), bool(p.get("tarp_displaced", True))))


@farming40_bp.post("/storage/borewell-pump")
@jwt_required()
def f40_borewell():
    p = request.get_json(silent=True) or {}
    return jsonify(check_borewell_pump(bool(p.get("dry_run_detected", False)), bool(p.get("unauthorized_person", True))))


@farming40_bp.post("/storage/canal-overflow")
@jwt_required()
def f40_canal_overflow():
    p = request.get_json(silent=True) or {}
    return jsonify(check_canal_drip_overflow(bool(p.get("overflow_detected", True)), str(p.get("block_name", "Plot B Drip"))))


@farming40_bp.post("/storage/chemical-lock")
@jwt_required()
def f40_chemical_lock():
    p = request.get_json(silent=True) or {}
    return jsonify(check_chemical_store_lock(bool(p.get("unauthorized_entry", True)), bool(p.get("spill_detected", False))))


@farming40_bp.post("/storage/rodent-godown")
@jwt_required()
def f40_rodent_godown():
    p = request.get_json(silent=True) or {}
    return jsonify(check_rodent_godown(int(p.get("rodent_detections_night", 4)), str(p.get("godown", "Paddy Store 1"))))


@farming40_bp.post("/storage/packhouse-grading")
@jwt_required()
def f40_packhouse_grading():
    p = request.get_json(silent=True) or {}
    return jsonify(check_packhouse_grading(int(p.get("crates_packed", 64)), int(p.get("labels_missing", 3))))


@farming40_bp.post("/storage/weighbridge")
@jwt_required()
def f40_weighbridge():
    p = request.get_json(silent=True) or {}
    return jsonify(check_weighbridge_harvest(float(p.get("visual_fill_pct", 65.0)), float(p.get("declared_tonnes", 8.5))))


@farming40_bp.post("/storage/generator-fuel")
@jwt_required()
def f40_generator_fuel():
    p = request.get_json(silent=True) or {}
    return jsonify(check_generator_fuel_tamper(bool(p.get("night_siphoning", True)), bool(p.get("cap_open", True))))


@farming40_bp.post("/storage/mandi-seal")
@jwt_required()
def f40_mandi_seal():
    p = request.get_json(silent=True) or {}
    return jsonify(check_mandi_dispatch_seal(str(p.get("truck_plate", "KA01AG4455")), bool(p.get("seal_verified", True))))


# --- Group 4: Machinery, Labor & Summaries (10) ---
@farming40_bp.post("/ops/tractor-checkout")
@jwt_required()
def f40_tractor_checkout():
    p = request.get_json(silent=True) or {}
    return jsonify(check_tractor_checkout(str(p.get("equipment", "Tractor-JD5050")), bool(p.get("returned_on_time", False))))


@farming40_bp.post("/ops/sprayer-ppe")
@jwt_required()
def f40_sprayer_ppe():
    p = request.get_json(silent=True) or {}
    return jsonify(check_sprayer_ppe(int(p.get("workers", 4)), int(p.get("ppe_compliant", 3))))


@farming40_bp.post("/ops/harvester-downtime")
@jwt_required()
def f40_harvester_downtime():
    p = request.get_json(silent=True) or {}
    return jsonify(check_harvester_downtime(float(p.get("idle_minutes", 45.0)), float(p.get("hourly_cost_rupees", 1800.0))))


@farming40_bp.post("/ops/well-pit-guard")
@jwt_required()
def f40_well_pit():
    p = request.get_json(silent=True) or {}
    return jsonify(check_well_pit_guard(bool(p.get("person_near_edge", True)), bool(p.get("lone_worker", True))))


@farming40_bp.post("/ops/labor-attendance")
@jwt_required()
def f40_labor_attendance():
    p = request.get_json(silent=True) or {}
    return jsonify(check_labor_attendance(int(p.get("expected_workers", 18)), int(p.get("present_workers", 16))))


@farming40_bp.post("/ops/tractor-fuel")
@jwt_required()
def f40_tractor_fuel():
    p = request.get_json(silent=True) or {}
    return jsonify(check_tractor_fuel_pilferage(bool(p.get("off_hours_person_near_tank", True))))


@farming40_bp.get("/summary/morning-brief")
@jwt_required()
def f40_morning_brief():
    org = db.session.get(Organization, _org_id())
    lang = request.args.get("lang", "en")
    alerts = Event.query.filter_by(organization_id=_org_id()).count()
    return jsonify(build_farming_morning_brief(org.name if org else "Smart Farm", lang, alerts))


@farming40_bp.get("/summary/highlights")
@jwt_required()
def f40_highlights():
    alerts = Event.query.filter_by(organization_id=_org_id()).count()
    return jsonify(build_farming_highlights(alerts))


@farming40_bp.get("/summary/protection-score")
@jwt_required()
def f40_protection_score():
    alerts = Event.query.filter_by(organization_id=_org_id()).count()
    return jsonify(compute_farm_protection_score(alerts, alerts))


@farming40_bp.get("/summary/plot-leaderboard")
@jwt_required()
def f40_plot_leaderboard():
    sites = [s.name for s in Site.query.filter_by(organization_id=_org_id()).all()]
    return jsonify(build_multi_plot_leaderboard(sites))
