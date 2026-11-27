"""Restaurant, Cafe & Cloud Kitchen analytics: table turnaround, waste monitor, packing proof, summary."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np


def analyze_table_turnaround(
    dining_minutes: list[float],
    reset_minutes: list[float],
    max_reset_sla_min: float = 5.0,
) -> dict[str, Any]:
    """Compute average dining duration, table reset delay, and slow-reset alerts."""
    if not dining_minutes:
        return {
            "tables_served": 0,
            "avg_dining_min": 0.0,
            "avg_reset_min": 0.0,
            "slow_resets": 0,
            "turnover_per_hour": 0.0,
        }
    avg_dine = sum(dining_minutes) / len(dining_minutes)
    avg_reset = sum(reset_minutes) / len(reset_minutes) if reset_minutes else 0.0
    slow = sum(1 for r in reset_minutes if r > max_reset_sla_min)
    total_cycle = max(1.0, avg_dine + avg_reset)
    return {
        "tables_served": len(dining_minutes),
        "avg_dining_min": round(avg_dine, 1),
        "avg_reset_min": round(avg_reset, 1),
        "slow_resets": slow,
        "turnover_per_hour": round(60.0 / total_cycle, 2),
    }


def check_waste_zone(
    frame_bgr: np.ndarray,
    fill_threshold: float = 0.35,
) -> dict[str, Any]:
    """Estimate waste-bin / dish-pit clutter ratio from edge & dark-fill density."""
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 140)
    clutter = float(np.count_nonzero(edges)) / max(1, edges.size)
    overflow = clutter >= fill_threshold
    return {
        "clutter_ratio": round(clutter, 3),
        "waste_overflow": overflow,
        "severity": "medium" if overflow else "low",
        "recommendation": "Clear kitchen waste bin / dish-pit." if overflow else "Waste zone clear.",
    }


def build_restaurant_summary_card(
    org_name: str,
    rider_breaches: int,
    hygiene_fails: int,
    packing_proofs: int,
    pos_voids_rupees: float,
    lang: str = "en",
) -> str:
    """Format a Restaurant/Cloud-Kitchen daily WhatsApp summary card (EN/TA/HI)."""
    l = (lang or "en").lower()
    if l == "ta":
        return (
            f"🍽️ *{org_name} — உணவக தினசரி சுருக்கம்*\n"
            f"• ரைடர் தாமதம்: {rider_breaches} | சுகாதார எச்சரிக்கை: {hygiene_fails}\n"
            f"• பேக்கிங் ஆதாரம்: {packing_proofs} | Petpooja ரத்து: ₹{pos_voids_rupees}"
        )
    if l == "hi":
        return (
            f"🍽️ *{org_name} — रेस्तरां दैनिक सारांश*\n"
            f"• राइडर देरी: {rider_breaches} | हाइजीन अलर्ट: {hygiene_fails}\n"
            f"• पैकिंग प्रूफ: {packing_proofs} | Petpooja वॉइड: ₹{pos_voids_rupees}"
        )
    return (
        f"🍽️ *{org_name} — Restaurant Daily Summary*\n"
        f"• Rider SLA Breaches: {rider_breaches} | Hygiene Alerts: {hygiene_fails}\n"
        f"• Packing Proofs Logged: {packing_proofs} | Petpooja Voids: ₹{pos_voids_rupees}"
    )


def evaluate_rush_hour_staffing(
    waiting_customers_and_riders: int,
    active_staff: int,
    ratio_threshold: float = 4.0,
) -> dict[str, Any]:
    """Alert when customer+rider load per staff member exceeds `ratio_threshold`."""
    effective_staff = max(1, active_staff)
    load_ratio = waiting_customers_and_riders / effective_staff
    understaffed = load_ratio >= ratio_threshold or (waiting_customers_and_riders >= 4 and active_staff == 0)
    return {
        "waiting_load": waiting_customers_and_riders,
        "active_staff": active_staff,
        "load_per_staff": round(load_ratio, 2),
        "understaffed": understaffed,
        "severity": "medium" if understaffed else "low",
        "recommendation": (
            "Call backup prep/counter staff — rush-hour bottleneck detected."
            if understaffed
            else "Staffing balanced for current order load."
        ),
    }


def check_cold_storage_door(
    door_open_seconds: float,
    after_hours: bool = False,
    max_open_seconds: float = 120.0,
) -> dict[str, Any]:
    """Flag cold-storage/freezer/bar-store door left open or accessed after hours."""
    spoilage_risk = door_open_seconds >= max_open_seconds
    alert = spoilage_risk or after_hours
    reasons: list[str] = []
    if spoilage_risk:
        reasons.append(f"Door open {int(door_open_seconds)}s (spoilage risk)")
    if after_hours:
        reasons.append("After-hours cold-storage/bar access")
    return {
        "door_open_seconds": door_open_seconds,
        "after_hours": after_hours,
        "alert_triggered": alert,
        "severity": "high" if after_hours else ("medium" if spoilage_risk else "low"),
        "reasons": reasons,
    }
