"""Retail sub-segment operational intelligence (Kirana, Supermarket, Pharmacy, Jewellery)."""

from __future__ import annotations

from typing import Any


def check_store_opening_sla(
    actual_open_minute: int,
    scheduled_open_minute: int = 9 * 60,
    staff_present: int = 1,
    grace_minutes: int = 10,
) -> dict[str, Any]:
    """
    Verify store opening SLA (minutes from midnight, e.g. 09:00 = 540).
    Flags late opening or unstaffed counter at opening.
    """
    delay_min = max(0, actual_open_minute - scheduled_open_minute)
    late = delay_min > grace_minutes
    unstaffed = staff_present <= 0
    verdict = "late_or_unstaffed" if (late or unstaffed) else "on_time"
    return {
        "verdict": verdict,
        "late": late,
        "unstaffed": unstaffed,
        "delay_minutes": delay_min,
        "staff_present": staff_present,
        "severity": "medium" if (late or unstaffed) else "low",
    }


def analyze_aisle_dwell(
    dwell_seconds_list: list[float],
    high_dwell_threshold: float = 45.0,
    purchased_count: int = 0,
) -> dict[str, Any]:
    """Measure aisle dwell time and conversion vs empty-handed walk-outs."""
    if not dwell_seconds_list:
        return {
            "visitors": 0,
            "avg_dwell_seconds": 0.0,
            "high_interest_visitors": 0,
            "conversion_pct": 0.0,
        }
    avg_dwell = sum(dwell_seconds_list) / len(dwell_seconds_list)
    high_interest = sum(1 for d in dwell_seconds_list if d >= high_dwell_threshold)
    conv = min(100.0, (purchased_count / len(dwell_seconds_list)) * 100.0)
    return {
        "visitors": len(dwell_seconds_list),
        "avg_dwell_seconds": round(avg_dwell, 1),
        "high_interest_visitors": high_interest,
        "conversion_pct": round(conv, 1),
    }


def verify_vendor_delivery(
    counted_crates: int,
    expected_crates: int,
    unit_value_rupees: float | None = None,
) -> dict[str, Any]:
    """Compare camera-counted unloaded crates vs supplier invoice quantity."""
    shortage = max(0, expected_crates - counted_crates)
    dispute = shortage > 0
    return {
        "counted_crates": counted_crates,
        "expected_crates": expected_crates,
        "shortage_crates": shortage,
        "short_delivery_dispute": dispute,
        "dispute_value_rupees": round(shortage * unit_value_rupees, 2) if unit_value_rupees is not None else None,
        "severity": "high" if dispute else "low",
    }


def check_pharmacy_restricted_cabinet(
    cabinet_opened: bool,
    pharmacist_present: bool,
) -> dict[str, Any]:
    """Schedule-H / Narcotics cabinet check: alert if opened without pharmacist present."""
    breach = cabinet_opened and not pharmacist_present
    return {
        "cabinet_opened": cabinet_opened,
        "pharmacist_present": pharmacist_present,
        "schedule_h_breach": breach,
        "severity": "high" if breach else "low",
        "message": "Restricted cabinet opened without pharmacist!" if breach else "Authorized access / closed.",
    }


def check_jewellery_security(
    tray_on_counter: bool,
    unattended_seconds: float,
    staff_count: int,
    vault_opened: bool = False,
) -> dict[str, Any]:
    """
    Jewellery showroom security rules:
    1. Tray left unattended (>= 30s with staff_count == 0) -> unattended_jewellery_tray
    2. Vault opened with < 2 staff present -> vault_dual_control_breach
    """
    unattended_alert = tray_on_counter and staff_count == 0 and unattended_seconds >= 30.0
    vault_breach = vault_opened and staff_count < 2
    alerts: list[str] = []
    if unattended_alert:
        alerts.append("unattended_jewellery_tray")
    if vault_breach:
        alerts.append("vault_dual_control_breach")

    return {
        "alerts": alerts,
        "alert_triggered": len(alerts) > 0,
        "severity": "high" if alerts else "low",
        "staff_count": staff_count,
    }


def format_retail_whatsapp_pnl_card(
    org_name: str,
    leak_rupees: float,
    walkaways: int,
    pos_count: int,
    restocks: int,
    top_action: str,
    lang: str = "en",
) -> str:
    """Format a concise morning WhatsApp P&L Leak Card in EN, TA, or HI."""
    l = (lang or "en").lower()
    if l == "ta":
        return (
            f"📊 *{org_name} — காலை வணிக அறிக்கை*\n"
            f"• இழப்பு மதிப்பு: ₹{leak_rupees}\n"
            f"• வரிசை விட்டு சென்றோர்: {walkaways} | POS பிழைகள்: {pos_count} | காலியான அலமாரி: {restocks}\n"
            f"✅ இன்றைய செயல்: {top_action}"
        )
    if l == "hi":
        return (
            f"📊 *{org_name} — सुबह की दुकान रिपोर्ट*\n"
            f"• अनुमानित नुकसान: ₹{leak_rupees}\n"
            f"• कतार से गए ग्राहक: {walkaways} | POS त्रुटियां: {pos_count} | खाली शेल्फ: {restocks}\n"
            f"✅ आज का कदम: {top_action}"
        )
    return (
        f"📊 *{org_name} — Morning P&L Leak Card*\n"
        f"• Est. Leakage (24h): ₹{leak_rupees}\n"
        f"• Queue Walk-Aways: {walkaways} | POS Exceptions: {pos_count} | Shelf Restocks: {restocks}\n"
        f"✅ Action Today: {top_action}"
    )
