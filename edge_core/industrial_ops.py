"""Factory, Workshop & Warehouse analytics: PPE, downtime, forklift safety, dock detention, fire-exit."""

from __future__ import annotations

import math
from typing import Any


def evaluate_factory_ppe_compliance(
    workers_checked: int,
    helmet_ok: int,
    vest_ok: int,
    gloves_ok: int,
) -> dict[str, Any]:
    """Compute PPE compliance % across helmet, vest, and gloves."""
    total_checks = max(1, workers_checked * 3)
    passed = min(total_checks, helmet_ok + vest_ok + gloves_ok)
    pct = round((passed / total_checks) * 100.0, 1)
    violations = max(0, total_checks - passed)
    return {
        "workers_checked": workers_checked,
        "ppe_compliance_pct": pct,
        "violations_count": violations,
        "severity": "high" if pct < 80.0 else ("medium" if violations > 0 else "low"),
    }


def analyze_machine_downtime(
    idle_minutes: float,
    shift_minutes: float = 480.0,
    cost_per_idle_hour_rupees: float | None = None,
) -> dict[str, Any]:
    """Track machine idle time and estimate lost production cost (₹)."""
    utilization = round(max(0.0, (shift_minutes - idle_minutes) / max(1.0, shift_minutes)) * 100.0, 1)
    idle_cost = round((idle_minutes / 60.0) * cost_per_idle_hour_rupees, 2) if cost_per_idle_hour_rupees is not None else None
    return {
        "idle_minutes": idle_minutes,
        "utilization_pct": utilization,
        "estimated_downtime_rupees": idle_cost,
        "alert_triggered": idle_minutes >= 45.0,
    }


def check_forklift_proximity(
    forklift_xy: tuple[float, float],
    pedestrians_xy: list[tuple[float, float]],
    safe_distance: float = 0.18,
) -> dict[str, Any]:
    """Flag near-miss if any pedestrian is within `safe_distance` of an active forklift."""
    near_misses = 0
    min_dist = 1.0
    for px, py in pedestrians_xy:
        d = math.hypot(forklift_xy[0] - px, forklift_xy[1] - py)
        min_dist = min(min_dist, d)
        if d < safe_distance:
            near_misses += 1
    return {
        "near_miss_detected": near_misses > 0,
        "pedestrians_at_risk": near_misses,
        "min_distance": round(min_dist, 3),
        "severity": "high" if near_misses > 0 else "low",
    }


def analyze_dock_detention(
    truck_wait_minutes: list[float],
    sla_minutes: float = 45.0,
    penalty_per_hour_rupees: float = 800.0,
) -> dict[str, Any]:
    """Measure loading-dock turnaround time and truck detention penalties."""
    if not truck_wait_minutes:
        return {"trucks": 0, "avg_wait_min": 0.0, "detention_breaches": 0, "detention_rupees": 0.0}
    breaches = [max(0.0, w - sla_minutes) for w in truck_wait_minutes if w > sla_minutes]
    penalty = round((sum(breaches) / 60.0) * penalty_per_hour_rupees, 2)
    return {
        "trucks": len(truck_wait_minutes),
        "avg_wait_min": round(sum(truck_wait_minutes) / len(truck_wait_minutes), 1),
        "detention_breaches": len(breaches),
        "detention_rupees": penalty,
    }


def check_fire_exit_clear(obstruction_pct: float, max_allowed_pct: float = 15.0) -> dict[str, Any]:
    """Flag blocked factory/warehouse fire exits."""
    blocked = obstruction_pct >= max_allowed_pct
    return {"fire_exit_blocked": blocked, "obstruction_pct": obstruction_pct, "severity": "high" if blocked else "low"}


def build_industrial_summary_card(
    org_name: str,
    ppe_violations: int,
    near_misses: int,
    dock_breaches: int,
    downtime_rupees: float | None,
    lang: str = "en",
) -> str:
    l = (lang or "en").lower()
    downtime_rupees = downtime_rupees if downtime_rupees is not None else "—"
    if l == "ta":
        return (
            f"🏭 *{org_name} — தொழிற்சாலை & கிடங்கு அறிக்கை*\n"
            f"• PPE மீறல்கள்: {ppe_violations} | போர்க்லிப்ட் எச்சரிக்கை: {near_misses}\n"
            f"• டாக் தாமதம்: {dock_breaches} | இயந்திர இழப்பு: ₹{downtime_rupees}"
        )
    if l == "hi":
        return (
            f"🏭 *{org_name} — फैक्ट्री और गोदाम सारांश*\n"
            f"• PPE उल्लंघन: {ppe_violations} | फोर्कलिफ्ट अलर्ट: {near_misses}\n"
            f"• डॉक देरी: {dock_breaches} | मशीन डाउनटाइम: ₹{downtime_rupees}"
        )
    return (
        f"🏭 *{org_name} — Factory & Warehouse Summary*\n"
        f"• PPE Violations: {ppe_violations} | Forklift Near-Misses: {near_misses}\n"
        f"• Dock Detention Breaches: {dock_breaches} | Idle Downtime: ₹{downtime_rupees}"
    )
