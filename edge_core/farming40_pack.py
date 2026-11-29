"""Phase 23: Business 5 (Smart Farming & Agri-Ops) — 40 Pain-Point AI Modules."""

from __future__ import annotations

from typing import Any


# ---------------------------------------------------------------------------
# Group 1: Crop & Field Perimeter (10 features)
# ---------------------------------------------------------------------------

def check_wild_animal_perimeter(species: str = "wild_boar", count: int = 2, deterrent_triggered: bool = True) -> dict[str, Any]:
    breach = count > 0
    return {
        "feature": "wild_animal_perimeter",
        "species": species,
        "count": count,
        "breach": breach,
        "deterrent_triggered": deterrent_triggered and breach,
        "severity": "critical" if breach else "normal",
        "est_crop_at_risk_rupees": count * 4500 if breach else 0,
    }


def check_stray_cattle_fence(breach_count: int = 1, gate_open_minutes: float = 8.0) -> dict[str, Any]:
    alert = breach_count > 0 or gate_open_minutes > 5.0
    return {
        "feature": "stray_cattle_fence_breach",
        "breach_count": breach_count,
        "gate_open_minutes": gate_open_minutes,
        "alert": alert,
        "severity": "high" if alert else "normal",
    }


def check_crop_theft_night(off_hours: bool = True, unauthorized_persons: int = 1, sacks_moved: int = 3) -> dict[str, Any]:
    alert = off_hours and unauthorized_persons > 0
    return {
        "feature": "crop_theft_night_watch",
        "off_hours": off_hours,
        "unauthorized_persons": unauthorized_persons,
        "sacks_moved": sacks_moved,
        "alert": alert,
        "est_loss_rupees": sacks_moved * 1800 if alert else 0,
    }


def check_field_fire_smoke(smoke_confidence: float = 0.88, zone: str = "Haystack Yard") -> dict[str, Any]:
    alert = smoke_confidence >= 0.55
    return {
        "feature": "fire_stubble_smoke",
        "zone": zone,
        "smoke_confidence": round(smoke_confidence, 2),
        "alert": alert,
        "severity": "critical" if alert else "normal",
    }


def check_bird_flock_scare(flock_size: int = 25, ultrasonic_scare_on: bool = True) -> dict[str, Any]:
    alert = flock_size >= 10
    return {
        "feature": "bird_flock_scare",
        "flock_size": flock_size,
        "ultrasonic_scare_on": ultrasonic_scare_on and alert,
        "alert": alert,
    }


def check_greenhouse_tear(tear_detected: bool = True, door_open_minutes: float = 14.0) -> dict[str, Any]:
    alert = tear_detected or door_open_minutes > 10.0
    return {
        "feature": "greenhouse_polyhouse_tear",
        "tear_detected": tear_detected,
        "door_open_minutes": door_open_minutes,
        "alert": alert,
    }


def check_nursery_shading(sun_lux_high: bool = True, shade_net_deployed: bool = False) -> dict[str, Any]:
    alert = sun_lux_high and not shade_net_deployed
    return {
        "feature": "nursery_shading_compliance",
        "sun_lux_high": sun_lux_high,
        "shade_net_deployed": shade_net_deployed,
        "alert": alert,
    }


def check_orchard_frost_watch(ambient_temp_c: float = 3.2, fog_detected: bool = True) -> dict[str, Any]:
    alert = ambient_temp_c <= 4.0
    return {
        "feature": "orchard_frost_smoke_watch",
        "ambient_temp_c": ambient_temp_c,
        "fog_detected": fog_detected,
        "alert": alert,
    }


def check_boundary_gate_tamper(tamper_detected: bool = True, unknown_plate: str = "TN38XY9012") -> dict[str, Any]:
    return {
        "feature": "boundary_gate_tamper",
        "tamper_detected": tamper_detected,
        "unknown_plate": unknown_plate,
        "alert": tamper_detected,
    }


def check_solar_panel_watch(night_motion: bool = True, inverter_door_open: bool = False) -> dict[str, Any]:
    alert = night_motion or inverter_door_open
    return {
        "feature": "solar_panel_theft_watch",
        "night_motion": night_motion,
        "inverter_door_open": inverter_door_open,
        "alert": alert,
    }


# ---------------------------------------------------------------------------
# Group 2: Livestock, Dairy & Poultry (10 features)
# ---------------------------------------------------------------------------

def check_cattle_headcount(expected: int = 42, detected: int = 40) -> dict[str, Any]:
    missing = max(0, expected - detected)
    return {
        "feature": "cattle_headcount_reconcile",
        "expected": expected,
        "detected": detected,
        "missing": missing,
        "alert": missing > 0,
    }


def check_calving_distress(lying_minutes: float = 95.0, restlessness_score: float = 0.82) -> dict[str, Any]:
    alert = lying_minutes > 60.0 or restlessness_score >= 0.75
    return {
        "feature": "calving_labor_distress",
        "lying_minutes": lying_minutes,
        "restlessness_score": restlessness_score,
        "alert": alert,
        "vet_dispatch_recommended": alert,
    }


def check_milking_hygiene(udder_washed: bool = True, gloves_worn: bool = False) -> dict[str, Any]:
    compliant = udder_washed and gloves_worn
    return {
        "feature": "milking_parlor_hygiene",
        "udder_washed": udder_washed,
        "gloves_worn": gloves_worn,
        "compliant": compliant,
        "alert": not compliant,
    }


def check_poultry_huddle(cluster_density: float = 0.86, shed: str = "Broiler Shed 2") -> dict[str, Any]:
    stress = cluster_density >= 0.75
    return {
        "feature": "poultry_huddle_stress",
        "shed": shed,
        "cluster_density": cluster_density,
        "stress_alert": stress,
    }


def check_feed_trough(fill_pct: float = 12.0, waterer_dry: bool = True) -> dict[str, Any]:
    alert = fill_pct < 20.0 or waterer_dry
    return {
        "feature": "feed_trough_empty",
        "fill_pct": fill_pct,
        "waterer_dry": waterer_dry,
        "alert": alert,
    }


def check_predator_coop(predator_type: str = "stray_dog", night_detected: bool = True) -> dict[str, Any]:
    return {
        "feature": "predator_coop_intrusion",
        "predator_type": predator_type,
        "alert": night_detected,
        "severity": "critical" if night_detected else "normal",
    }


def check_milk_can_tamper(lid_opened_unauthorized: bool = True, bay: str = "Collection Bay A") -> dict[str, Any]:
    return {
        "feature": "milk_can_tamper_dilute",
        "bay": bay,
        "alert": lid_opened_unauthorized,
    }


def check_barn_ventilation_fan(fan_rpm_zero: bool = True, shed_temp_c: float = 34.5) -> dict[str, Any]:
    alert = fan_rpm_zero or shed_temp_c > 32.0
    return {
        "feature": "barn_ventilation_fan_stop",
        "fan_rpm_zero": fan_rpm_zero,
        "shed_temp_c": shed_temp_c,
        "alert": alert,
    }


def check_livestock_immobility(animal_id: str = "COW-14", immobile_minutes: float = 130.0) -> dict[str, Any]:
    alert = immobile_minutes >= 90.0
    return {
        "feature": "livestock_limp_immobility",
        "animal_id": animal_id,
        "immobile_minutes": immobile_minutes,
        "alert": alert,
    }


def check_egg_tray_count(counted_trays: int = 148, expected_trays: int = 150) -> dict[str, Any]:
    variance = expected_trays - counted_trays
    return {
        "feature": "egg_collection_bay_count",
        "counted_trays": counted_trays,
        "expected_trays": expected_trays,
        "variance": variance,
        "alert": variance > 0,
    }


# ---------------------------------------------------------------------------
# Group 3: Storage, Cold-Chain & Irrigation (10 features)
# ---------------------------------------------------------------------------

def check_cold_storage_door(open_minutes: float = 9.5, room_temp_c: float = 7.8) -> dict[str, Any]:
    alert = open_minutes > 5.0 or room_temp_c > 6.0
    return {
        "feature": "cold_storage_door_open",
        "open_minutes": open_minutes,
        "room_temp_c": room_temp_c,
        "alert": alert,
        "est_spoilage_risk_rupees": 12000 if alert else 0,
    }


def check_grain_silo_leak(wet_patch_detected: bool = True, tarp_displaced: bool = True) -> dict[str, Any]:
    alert = wet_patch_detected or tarp_displaced
    return {
        "feature": "grain_silo_moisture_leak",
        "wet_patch_detected": wet_patch_detected,
        "tarp_displaced": tarp_displaced,
        "alert": alert,
    }


def check_borewell_pump(dry_run_detected: bool = False, unauthorized_person: bool = True) -> dict[str, Any]:
    alert = dry_run_detected or unauthorized_person
    return {
        "feature": "borewell_pump_run_dry",
        "dry_run_detected": dry_run_detected,
        "unauthorized_person": unauthorized_person,
        "alert": alert,
    }


def check_canal_drip_overflow(overflow_detected: bool = True, block_name: str = "Plot B Drip") -> dict[str, Any]:
    return {
        "feature": "canal_drip_overflow",
        "block_name": block_name,
        "alert": overflow_detected,
    }


def check_chemical_store_lock(unauthorized_entry: bool = True, spill_detected: bool = False) -> dict[str, Any]:
    alert = unauthorized_entry or spill_detected
    return {
        "feature": "fertilizer_pesticide_lock",
        "unauthorized_entry": unauthorized_entry,
        "spill_detected": spill_detected,
        "alert": alert,
    }


def check_rodent_godown(rodent_detections_night: int = 4, godown: str = "Paddy Store 1") -> dict[str, Any]:
    return {
        "feature": "rodent_godown_activity",
        "godown": godown,
        "rodent_detections_night": rodent_detections_night,
        "alert": rodent_detections_night > 0,
    }


def check_packhouse_grading(crates_packed: int = 64, labels_missing: int = 3) -> dict[str, Any]:
    return {
        "feature": "packhouse_grading_sop",
        "crates_packed": crates_packed,
        "labels_missing": labels_missing,
        "alert": labels_missing > 0,
    }


def check_weighbridge_harvest(visual_fill_pct: float = 65.0, declared_tonnes: float = 8.5) -> dict[str, Any]:
    mismatch = visual_fill_pct < 75.0 and declared_tonnes >= 8.0
    return {
        "feature": "weighbridge_harvest_match",
        "visual_fill_pct": visual_fill_pct,
        "declared_tonnes": declared_tonnes,
        "mismatch": mismatch,
    }


def check_generator_fuel_tamper(night_siphoning: bool = True, cap_open: bool = True) -> dict[str, Any]:
    return {
        "feature": "chiller_generator_fuel",
        "night_siphoning": night_siphoning,
        "cap_open": cap_open,
        "alert": night_siphoning or cap_open,
    }


def check_mandi_dispatch_seal(truck_plate: str = "KA01AG4455", seal_verified: bool = True) -> dict[str, Any]:
    return {
        "feature": "mandi_dispatch_seal",
        "truck_plate": truck_plate,
        "seal_verified": seal_verified,
        "dispute_proof_ready": seal_verified,
    }


# ---------------------------------------------------------------------------
# Group 4: Machinery, Labor & Summaries (10 features)
# ---------------------------------------------------------------------------

def check_tractor_checkout(equipment: str = "Tractor-JD5050", returned_on_time: bool = False) -> dict[str, Any]:
    return {
        "feature": "tractor_implement_checkout",
        "equipment": equipment,
        "returned_on_time": returned_on_time,
        "alert": not returned_on_time,
    }


def check_sprayer_ppe(workers: int = 4, ppe_compliant: int = 3) -> dict[str, Any]:
    violations = max(0, workers - ppe_compliant)
    return {
        "feature": "sprayer_ppe_compliance",
        "workers": workers,
        "ppe_compliant": ppe_compliant,
        "violations": violations,
        "alert": violations > 0,
    }


def check_harvester_downtime(idle_minutes: float = 45.0, hourly_cost_rupees: float = 1800.0) -> dict[str, Any]:
    loss = round((idle_minutes / 60.0) * hourly_cost_rupees, 2)
    return {
        "feature": "harvester_idle_downtime",
        "idle_minutes": idle_minutes,
        "est_idle_cost_rupees": loss,
        "alert": idle_minutes > 20.0,
    }


def check_well_pit_guard(person_near_edge: bool = True, lone_worker: bool = True) -> dict[str, Any]:
    alert = person_near_edge and lone_worker
    return {
        "feature": "well_pit_fall_guard",
        "person_near_edge": person_near_edge,
        "lone_worker": lone_worker,
        "alert": alert,
        "severity": "critical" if alert else "normal",
    }


def check_labor_attendance(expected_workers: int = 18, present_workers: int = 16) -> dict[str, Any]:
    return {
        "feature": "labor_shift_attendance",
        "expected_workers": expected_workers,
        "present_workers": present_workers,
        "shortfall": max(0, expected_workers - present_workers),
    }


def check_tractor_fuel_pilferage(off_hours_person_near_tank: bool = True) -> dict[str, Any]:
    return {
        "feature": "tractor_fuel_pilferage",
        "alert": off_hours_person_near_tank,
        "est_fuel_at_risk_rupees": 2500 if off_hours_person_near_tank else 0,
    }


def build_farming_morning_brief(farm_name: str, language: str = "en", alerts_24h: int = 3) -> dict[str, Any]:
    templates = {
        "en": f"{farm_name} Morning Farm Brief: {alerts_24h} priority alerts (perimeter, livestock & cold-room monitored 24x7).",
        "ta": f"{farm_name} காலை பண்ணை சுருக்கம்: {alerts_24h} முக்கிய எச்சரிக்கைகள் (வயல், கால்நடை & குளிர்பதன அறை 24x7 கண்காணிப்பு).",
        "hi": f"{farm_name} सुबह की फार्म रिपोर्ट: {alerts_24h} मुख्य अलर्ट (खेत, पशुधन और कोल्ड स्टोरेज 24x7 निगरानी में)।",
    }
    return {
        "feature": "morning_farm_brief",
        "language": language,
        "brief": templates.get(language, templates["en"]),
        "alerts_24h": alerts_24h,
    }


def build_farming_highlights(alerts_24h: int = 3, est_saved_rupees: int = 24500) -> dict[str, Any]:
    return {
        "feature": "farm_highlights",
        "alerts_24h": alerts_24h,
        "est_saved_rupees": est_saved_rupees,
        "highlights": [
            "Wild-boar perimeter deterrent prevented crop damage in North Plot",
            "Cold-storage door left open >9m flagged before produce spoilage",
            "Mandi truck dispatch seal verified with 15s video proof",
        ],
    }


def compute_farm_protection_score(alerts_24h: int = 3, resolved_count: int = 3) -> dict[str, Any]:
    score = max(55, min(100, 100 - max(0, alerts_24h - resolved_count) * 8))
    return {
        "feature": "farm_loss_prevented_score",
        "protection_score": score,
        "verdict": "PROTECTED" if score >= 85 else "ACTION_NEEDED",
    }


def build_multi_plot_leaderboard(sites: list[str]) -> dict[str, Any]:
    board = [
        {"plot_name": s, "protection_score": max(76, 98 - idx * 4), "rank": idx + 1}
        for idx, s in enumerate(sites or ["North Orchard", "Dairy & Silo Block"])
    ]
    return {"feature": "multi_plot_leaderboard", "leaderboard": board}
