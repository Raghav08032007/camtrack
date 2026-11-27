"""30 Major Industrial, Factory, Workshop & Warehouse Pain-Point Analytics Helpers."""

from __future__ import annotations

from typing import Any


# 1. Hard-hat + chin-strap
def check_hardhat_chinstrap(workers: int, compliant: int) -> dict[str, Any]:
    pct = round((compliant / max(1, workers)) * 100.0, 1)
    return {"workers": workers, "compliant": compliant, "compliance_pct": pct, "alert_triggered": pct < 100.0}


# 2. Welding / Grinding Eye-Shield
def check_eye_shield(sparks_detected: bool, shield_worn: bool) -> dict[str, Any]:
    breach = sparks_detected and not shield_worn
    return {"sparks_detected": sparks_detected, "shield_worn": shield_worn, "eye_safety_breach": breach, "severity": "high" if breach else "low"}


# 3. Lone-Worker Immobility / Man-Down
def check_lone_worker_immobility(workers_present: int, immobile_seconds: float, max_immobile: float = 90.0) -> dict[str, Any]:
    alert = workers_present == 1 and immobile_seconds >= max_immobile
    return {"lone_worker_alert": alert, "immobile_seconds": immobile_seconds, "severity": "high" if alert else "low"}


# 4. High-Voltage / Press Restricted Zone
def check_hv_zone_breach(authorized_badge: bool, person_inside: bool) -> dict[str, Any]:
    breach = person_inside and not authorized_badge
    return {"hv_zone_breach": breach, "severity": "high" if breach else "low"}


# 5. Chemical / Acid Spill Check
def check_chemical_spill(puddle_area_pct: float, max_pct: float = 3.0) -> dict[str, Any]:
    spill = puddle_area_pct >= max_pct
    return {"chemical_spill": spill, "puddle_area_pct": puddle_area_pct, "severity": "high" if spill else "low"}


# 6. Confined-Space Buddy System (>=2 workers required)
def check_confined_space_buddy(workers_at_tank: int, entry_active: bool) -> dict[str, Any]:
    violation = entry_active and workers_at_tank < 2
    return {"buddy_system_violation": violation, "workers_at_tank": workers_at_tank, "severity": "high" if violation else "low"}


# 7. Overhead Crane Under-Load Exclusion
def check_crane_exclusion(crane_active: bool, persons_under_load: int) -> dict[str, Any]:
    danger = crane_active and persons_under_load > 0
    return {"crane_exclusion_breach": danger, "persons_under_load": persons_under_load, "severity": "high" if danger else "low"}


# 8. Ergonomic Heavy-Lift Posture
def check_heavy_lift_posture(back_bend_deg: float, load_kg: float) -> dict[str, Any]:
    unsafe = back_bend_deg >= 45.0 and load_kg >= 15.0
    return {"unsafe_lift_alert": unsafe, "back_bend_deg": back_bend_deg, "load_kg": load_kg}


# 9. Assembly-Line Cycle-Time Bottleneck
def check_cycle_time_bottleneck(actual_sec: float, target_sec: float) -> dict[str, Any]:
    bottleneck = actual_sec > target_sec * 1.25
    return {"actual_sec": actual_sec, "target_sec": target_sec, "bottleneck_detected": bottleneck}


# 10. Conveyor Jam / Stoppage
def check_conveyor_jam(stopped_seconds: float, scheduled_running: bool) -> dict[str, Any]:
    jam = scheduled_running and stopped_seconds >= 30.0
    return {"conveyor_jam_alert": jam, "stopped_seconds": stopped_seconds, "severity": "medium" if jam else "low"}


# 11. Shift Handover Headcount Reconciliation
def reconcile_shift_headcount(expected_workers: int, counted_workers: int) -> dict[str, Any]:
    diff = counted_workers - expected_workers
    return {"expected": expected_workers, "counted": counted_workers, "variance": diff, "shortage_alert": diff < 0}


# 12. OEE Calculator (Availability * Performance * Quality)
def compute_oee(availability_pct: float, performance_pct: float, quality_pct: float) -> dict[str, Any]:
    oee = round((availability_pct / 100.0) * (performance_pct / 100.0) * (quality_pct / 100.0) * 100.0, 1)
    return {"oee_pct": oee, "world_class": oee >= 85.0}


# 13. Tool-Crib Checkout Log
def check_tool_crib(tools_checked_out: int, tools_returned: int) -> dict[str, Any]:
    unreturned = max(0, tools_checked_out - tools_returned)
    return {"unreturned_tools": unreturned, "alert_triggered": unreturned > 0}


# 14. Packaging Seal & Label Check
def check_packaging_label(packages_total: int, packages_labeled: int) -> dict[str, Any]:
    missing = max(0, packages_total - packages_labeled)
    return {"missing_labels": missing, "quality_pass": missing == 0}


# 15. Scrap-Bin Overflow & Metal Pilferage
def check_scrap_bin(fill_pct: float, after_hours_access: bool) -> dict[str, Any]:
    alert = fill_pct >= 85.0 or after_hours_access
    return {"alert_triggered": alert, "fill_pct": fill_pct, "after_hours_access": after_hours_access}


# 16. Pallet Stack Height & Tilt Safety
def check_pallet_tilt(tilt_deg: float, stack_levels: int) -> dict[str, Any]:
    unsafe = tilt_deg >= 8.0 or stack_levels > 4
    return {"pallet_unsafe": unsafe, "tilt_deg": tilt_deg, "stack_levels": stack_levels, "severity": "high" if unsafe else "low"}


# 17. Cold-Warehouse Bay Door Seal
def check_cold_bay_seal(open_seconds: float, max_sec: float = 120.0) -> dict[str, Any]:
    breach = open_seconds >= max_sec
    return {"seal_breach": breach, "open_seconds": open_seconds}


# 18. Weighbridge Plate & Weight Match
def check_weighbridge_match(expected_kg: float, actual_kg: float, tolerance_kg: float = 50.0) -> dict[str, Any]:
    diff = round(actual_kg - expected_kg, 1)
    mismatch = abs(diff) > tolerance_kg
    return {"weight_variance_kg": diff, "mismatch_alert": mismatch, "severity": "high" if mismatch else "low"}


# 19. Unscheduled Night-Gate Entry
def check_night_gate(after_hours: bool, scheduled_truck: bool) -> dict[str, Any]:
    alert = after_hours and not scheduled_truck
    return {"unscheduled_entry_alert": alert, "severity": "high" if alert else "low"}


# 20. Dispatch Carton Count vs Challan
def check_dispatch_count(counted_cartons: int, challan_cartons: int) -> dict[str, Any]:
    diff = counted_cartons - challan_cartons
    return {"counted_cartons": counted_cartons, "challan_cartons": challan_cartons, "discrepancy": diff, "alert_triggered": diff != 0}


# 21. Cross-Dock Staging Congestion
def check_staging_congestion(occupied_pct: float) -> dict[str, Any]:
    congested = occupied_pct >= 80.0
    return {"congested": congested, "occupied_pct": occupied_pct}


# 22. Hazmat Drum Spacing Check
def check_hazmat_spacing(min_gap_cm: float, required_gap_cm: float = 60.0) -> dict[str, Any]:
    violation = min_gap_cm < required_gap_cm
    return {"spacing_violation": violation, "min_gap_cm": min_gap_cm, "severity": "high" if violation else "low"}


# 28. Contractor Safety Induction Check
def check_contractor_induction(contractors_on_site: int, inducted_count: int) -> dict[str, Any]:
    uninducted = max(0, contractors_on_site - inducted_count)
    return {"uninducted_contractors": uninducted, "compliant": uninducted == 0}


# 29. Compressor Room Overheat / Smoke
def check_compressor_room(temp_c: float, smoke_detected: bool) -> dict[str, Any]:
    alert = temp_c >= 65.0 or smoke_detected
    return {"alert_triggered": alert, "temp_c": temp_c, "smoke_detected": smoke_detected, "severity": "high" if alert else "low"}
