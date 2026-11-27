"""30 Major Features for Business #4 (Clinics, Schools, Societies, Petrol Pumps, Salons/Gyms, Hotels)."""

from __future__ import annotations
from typing import Any


# 1-5 Clinics & Hospitals
def check_triage_crowd(patients: int, capacity: int = 10) -> dict[str, Any]:
    return {"patients": patients, "overcrowded": patients > capacity, "severity": "high" if patients > capacity else "low"}


def check_icu_access(authorized_badge: bool, entered: bool) -> dict[str, Any]:
    breach = entered and not authorized_badge
    return {"icu_breach": breach, "severity": "high" if breach else "low"}


def check_corridor_clear(blocked_pct: float) -> dict[str, Any]:
    return {"corridor_blocked": blocked_pct >= 20.0, "blocked_pct": blocked_pct}


def check_ambulance_bay(parked_non_ambulance: int) -> dict[str, Any]:
    return {"bay_obstructed": parked_non_ambulance > 0, "severity": "high" if parked_non_ambulance > 0 else "low"}


def check_clinic_hygiene(mask_pct: float, sanitizer_used: bool) -> dict[str, Any]:
    return {"hygiene_pass": mask_pct >= 90.0 and sanitizer_used, "mask_pct": mask_pct}


# 6-10 Schools, Colleges & Hostels
def check_perimeter_jump(fence_zone_crossed: bool, after_hours: bool) -> dict[str, Any]:
    alert = fence_zone_crossed and after_hours
    return {"perimeter_breach": alert, "severity": "high" if alert else "low"}


def check_bus_boarding(boarded: int, expected: int) -> dict[str, Any]:
    missing = max(0, expected - boarded)
    return {"boarded": boarded, "expected": expected, "missing_students": missing, "alert_triggered": missing > 0}


def check_lab_access(unlocked_after_hours: bool, persons: int) -> dict[str, Any]:
    return {"lab_breach": unlocked_after_hours and persons > 0}


def check_hostel_curfew(late_entries: int) -> dict[str, Any]:
    return {"curfew_violations": late_entries, "alert_triggered": late_entries > 0}


def check_playground_crowd_spike(density_count: int, threshold: int = 20) -> dict[str, Any]:
    return {"crowd_spike_alert": density_count >= threshold, "density_count": density_count}


# 11-15 Residential Societies
def check_guard_presence(guard_present: bool, night_shift: bool) -> dict[str, Any]:
    alert = night_shift and not guard_present
    return {"guard_missing_alert": alert, "severity": "high" if alert else "low"}


def check_terrace_motion(after_hours: bool, motion_detected: bool) -> dict[str, Any]:
    return {"terrace_alert": after_hours and motion_detected}


def check_ev_parking_overstay(parked_minutes: float, max_min: float = 120.0) -> dict[str, Any]:
    return {"overstay_alert": parked_minutes > max_min, "parked_minutes": parked_minutes}


def check_delivery_hold(wait_minutes: float, max_min: float = 15.0) -> dict[str, Any]:
    return {"hold_exceeded": wait_minutes > max_min, "wait_minutes": wait_minutes}


def check_common_area(lights_on_empty: bool, clutter_detected: bool) -> dict[str, Any]:
    return {"action_needed": lights_on_empty or clutter_detected, "lights_on_empty": lights_on_empty, "clutter_detected": clutter_detected}


# 16-20 Petrol Pumps & Showrooms
def check_tanker_safety(cones_placed: bool, grounding_cable_attached: bool) -> dict[str, Any]:
    safe = cones_placed and grounding_cable_attached
    return {"tanker_safe": safe, "severity": "low" if safe else "high"}


def check_cash_cabin(night_locked: bool, staff_count: int) -> dict[str, Any]:
    return {"cabin_secure": night_locked and staff_count >= 1}


def check_dispenser_tamper(after_hours: bool, person_at_nozzle: bool) -> dict[str, Any]:
    return {"tamper_alert": after_hours and person_at_nozzle, "severity": "high" if (after_hours and person_at_nozzle) else "low"}


def check_air_bay_queue(waiting_vehicles: int) -> dict[str, Any]:
    return {"queue_congested": waiting_vehicles >= 4, "waiting_vehicles": waiting_vehicles}


def check_test_drive_log(vehicle_exited: bool, gate_pass_logged: bool) -> dict[str, Any]:
    return {"unlogged_exit_alert": vehicle_exited and not gate_pass_logged}


# 21-25 Salons, Gyms & Coaching Centres
def check_equipment_bottleneck(waiters_count: int) -> dict[str, Any]:
    return {"bottleneck": waiters_count >= 3, "waiters_count": waiters_count}


def check_staff_coverage(clients: int, staff: int) -> dict[str, Any]:
    return {"understaffed": clients > staff * 4, "ratio": round(clients / max(1, staff), 1)}


def check_locker_watch(unattended_bag_min: float, tailgating: bool) -> dict[str, Any]:
    return {"locker_alert": unattended_bag_min >= 10.0 or tailgating}


def check_class_occupancy(present: int, capacity: int) -> dict[str, Any]:
    return {"occupancy_pct": round((present / max(1, capacity)) * 100.0, 1), "over_capacity": present > capacity}


def check_station_reset(reset_minutes: float, max_min: float = 5.0) -> dict[str, Any]:
    return {"slow_reset": reset_minutes > max_min, "reset_minutes": reset_minutes}


# 26-28 Hotels & Guesthouses
def check_pool_safety(night_closed: bool, person_in_pool_zone: bool) -> dict[str, Any]:
    alert = night_closed and person_in_pool_zone
    return {"pool_safety_alert": alert, "severity": "high" if alert else "low"}


def check_corridor_cart(blocked_minutes: float) -> dict[str, Any]:
    return {"corridor_blocked": blocked_minutes >= 20.0, "blocked_minutes": blocked_minutes}


def check_valet_wait(wait_minutes: float) -> dict[str, Any]:
    return {"slow_valet": wait_minutes >= 8.0, "wait_minutes": wait_minutes}
