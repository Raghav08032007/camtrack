"""Analytics helpers for Clinics, Schools, Residential Societies, Petrol Pumps, Salons/Gyms & Hotels."""

from __future__ import annotations

from typing import Any


def check_clinic_wait_and_pharmacy(
    waiting_patients: int,
    avg_wait_minutes: float,
    pharmacy_after_hours_entry: bool = False,
) -> dict[str, Any]:
    long_wait = avg_wait_minutes >= 20.0 or waiting_patients >= 12
    return {
        "waiting_patients": waiting_patients,
        "avg_wait_minutes": avg_wait_minutes,
        "long_wait_alert": long_wait,
        "pharmacy_breach": pharmacy_after_hours_entry,
        "privacy_blur_enforced": True,
        "severity": "high" if pharmacy_after_hours_entry else ("medium" if long_wait else "low"),
    }


def check_school_curfew_and_gate(
    after_curfew_entries: int,
    gate_crowd_count: int,
    minors_blur_active: bool = True,
) -> dict[str, Any]:
    curfew_alert = after_curfew_entries > 0
    congestion = gate_crowd_count >= 25
    return {
        "curfew_alert": curfew_alert,
        "after_curfew_entries": after_curfew_entries,
        "gate_congestion": congestion,
        "minors_blur_active": minors_blur_active,
        "severity": "high" if curfew_alert else ("medium" if congestion else "low"),
    }


def check_society_gate_tailgating(
    vehicles_passed: int,
    barrier_opens: int,
    no_parking_violations: int = 0,
) -> dict[str, Any]:
    tailgating_count = max(0, vehicles_passed - barrier_opens)
    return {
        "tailgating_detected": tailgating_count > 0,
        "tailgating_count": tailgating_count,
        "no_parking_violations": no_parking_violations,
        "severity": "high" if tailgating_count > 0 else ("medium" if no_parking_violations > 0 else "low"),
    }


def check_petrol_forecourt_safety(
    vehicle_exited_without_bill: bool,
    flame_or_smoking_near_pump: bool,
    avg_bay_minutes: float = 4.0,
) -> dict[str, Any]:
    alert = vehicle_exited_without_bill or flame_or_smoking_near_pump
    return {
        "drive_off_theft": vehicle_exited_without_bill,
        "forecourt_fire_risk": flame_or_smoking_near_pump,
        "avg_bay_minutes": avg_bay_minutes,
        "alert_triggered": alert,
        "severity": "high" if alert else "low",
    }


def analyze_empty_hour_offers(hourly_occupancy_pct: dict[int, float]) -> dict[str, Any]:
    empty_hours = [h for h, pct in sorted(hourly_occupancy_pct.items()) if pct < 25.0]
    return {
        "empty_hours": empty_hours,
        "empty_hours_count": len(empty_hours),
        "offer_suggestion": (
            f"Run 20% off-peak promo during hours {empty_hours[:3]} to boost utilization."
            if empty_hours
            else "All operating hours are well-utilized."
        ),
    }


def check_hotel_corridor_and_vip(
    checkin_wait_minutes: float,
    fire_exit_blocked: bool = False,
    staff_zone_breach: bool = False,
) -> dict[str, Any]:
    slow_checkin = checkin_wait_minutes >= 8.0
    return {
        "slow_checkin": slow_checkin,
        "fire_exit_blocked": fire_exit_blocked,
        "staff_zone_breach": staff_zone_breach,
        "severity": "high" if (fire_exit_blocked or staff_zone_breach) else ("medium" if slow_checkin else "low"),
    }
