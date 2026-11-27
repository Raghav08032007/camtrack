"""20 Pain-Point-Solving Analytics & Compliance Helpers (no Flask imports)."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np


# 1. Kitchen-Pass Ticket Aging
def check_ticket_aging(orders: list[dict[str, Any]], max_pass_seconds: float = 300.0) -> dict[str, Any]:
    aged = [o for o in orders if float(o.get("wait_seconds", 0)) > max_pass_seconds]
    return {
        "total_orders": len(orders),
        "aged_orders_count": len(aged),
        "aged_order_ids": [o.get("order_id") for o in aged],
        "alert_triggered": len(aged) > 0,
    }


# 2. Delivery Bag Tamper-Seal Verification
def check_tamper_seal(orders_sealed: list[bool]) -> dict[str, Any]:
    unsealed = sum(1 for s in orders_sealed if not s)
    return {
        "checked": len(orders_sealed),
        "unsealed_count": unsealed,
        "compliance_pct": round(((len(orders_sealed) - unsealed) / max(1, len(orders_sealed))) * 100.0, 1),
        "alert_triggered": unsealed > 0,
    }


# 3. Dining Spill & Wet-Floor Hazard
def detect_floor_spill(frame_bgr: np.ndarray) -> dict[str, Any]:
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    # Glossy wet patches: high brightness (V>200) and low saturation (S<35)
    gloss_mask = (hsv[:, :, 2] > 200) & (hsv[:, :, 1] < 35)
    ratio = float(gloss_mask.sum()) / max(1, gloss_mask.size)
    detected = 0.04 <= ratio <= 0.65
    return {"gloss_ratio": round(ratio, 4), "spill_detected": detected, "severity": "high" if detected else "low"}


# 4. Pest / Rodent After-Hours Floor Motion
def detect_after_hours_pest(ground_motion_blobs: list[dict[str, Any]], after_hours: bool = True) -> dict[str, Any]:
    small_blobs = [b for b in ground_motion_blobs if 0.0005 <= float(b.get("area_ratio", 0)) <= 0.015 and float(b.get("y_center", 0)) >= 0.7]
    detected = after_hours and len(small_blobs) > 0
    return {"pest_alert": detected, "candidate_count": len(small_blobs), "severity": "medium" if detected else "low"}


# 5. Gas-Bank / LPG Leak & Valve Access
def check_gas_bank_safety(after_hours_access: bool, haze_detected: bool) -> dict[str, Any]:
    alert = after_hours_access or haze_detected
    return {
        "alert_triggered": alert,
        "after_hours_access": after_hours_access,
        "haze_detected": haze_detected,
        "severity": "high" if alert else "low",
    }


# 6. Closing Checklist Verifier
def verify_closing_checklist(shutter_closed: bool, stove_off: bool, lights_off: bool, floor_clear: bool) -> dict[str, Any]:
    checks = {"shutter_closed": shutter_closed, "stove_off": stove_off, "lights_off": lights_off, "floor_clear": floor_clear}
    passed = sum(1 for v in checks.values() if v)
    score = int((passed / 4) * 100)
    return {"closing_score": score, "passed_all": score == 100, "checks": checks}


# 7. Cashier Till Reconciliation
def audit_cash_till(expected_rupees: float, counted_rupees: float, tolerance_rupees: float = 100.0) -> dict[str, Any]:
    variance = round(counted_rupees - expected_rupees, 2)
    flagged = abs(variance) > tolerance_rupees
    return {"expected_rupees": expected_rupees, "counted_rupees": counted_rupees, "variance_rupees": variance, "discrepancy_flagged": flagged}


# 8. VIP / Loyalty Greeter (Non-biometric QR/Plate)
def match_vip_arrival(identifier: str, vip_list: list[str]) -> dict[str, Any]:
    norm = identifier.strip().upper()
    matched = norm in {v.strip().upper() for v in vip_list}
    return {"identifier": norm, "is_vip": matched, "greeting": f"VIP guest {norm} arrived!" if matched else "Standard guest."}


# 9. Washroom Cleanliness Cadence
def check_washroom_cadence(visits_since_clean: int, max_visits: int = 15) -> dict[str, Any]:
    due = visits_since_clean >= max_visits
    return {"visits_since_clean": visits_since_clean, "cleaning_due": due, "severity": "medium" if due else "low"}


# 10. Exhaust Hood Smoke Check
def check_exhaust_hood_smoke(frame_bgr: np.ndarray) -> dict[str, Any]:
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    # Dense grey/white smoke under hood: V in [110, 230], S < 45
    smoke_mask = (hsv[:, :, 2] >= 110) & (hsv[:, :, 2] <= 230) & (hsv[:, :, 1] < 45)
    ratio = float(smoke_mask.sum()) / max(1, smoke_mask.size)
    return {"smoke_ratio": round(ratio, 3), "hood_smoke_alert": ratio > 0.30}


# 11. Camera Tamper / Angle-Shift Detector
def detect_camera_angle_shift(baseline_bgr: np.ndarray, current_bgr: np.ndarray, diff_threshold: float = 0.45) -> dict[str, Any]:
    g1 = cv2.Canny(cv2.cvtColor(cv2.resize(baseline_bgr, (160, 90)), cv2.COLOR_BGR2GRAY), 60, 150)
    g2 = cv2.Canny(cv2.cvtColor(cv2.resize(current_bgr, (160, 90)), cv2.COLOR_BGR2GRAY), 60, 150)
    union = float(np.count_nonzero((g1 > 0) | (g2 > 0)))
    inter = float(np.count_nonzero((g1 > 0) & (g2 > 0)))
    iou = inter / union if union > 0 else 1.0
    shifted = (1.0 - iou) >= diff_threshold
    return {"edge_overlap": round(iou, 3), "angle_shifted_or_tampered": shifted, "severity": "high" if shifted else "low"}


# 12. Night-IR & Low-Light Readiness Grader
def grade_night_ir_readiness(frame_bgr: np.ndarray) -> dict[str, Any]:
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    mean_v = float(gray.mean())
    std_v = float(gray.std())
    ir_hotspot_pct = float((gray > 245).sum()) / max(1, gray.size) * 100.0
    score = 100
    if mean_v < 25:
        score -= 40
    if std_v < 15:
        score -= 30
    if ir_hotspot_pct > 15:
        score -= 20
    return {"night_score": max(0, score), "mean_luma": round(mean_v, 1), "contrast_std": round(std_v, 1), "ir_glare_pct": round(ir_hotspot_pct, 1)}


# 13. India April-2026 Camera Certification Checker
def check_camera_certification(brand: str, stqc_certified: bool, firmware_updated: bool) -> dict[str, Any]:
    compliant = stqc_certified and firmware_updated
    return {
        "brand": brand,
        "stqc_certified": stqc_certified,
        "firmware_updated": firmware_updated,
        "india_2026_compliant": compliant,
        "advice": "Compliant for internet-connected deployment." if compliant else "Keep camera on isolated LAN behind edge box (outbound-only) or upgrade to STQC-certified firmware.",
    }


# 15. Smart Alert Deduplicator / Anti-Fatigue Filter
def deduplicate_alerts(alerts: list[dict[str, Any]], cooldown_seconds: int = 60, min_confidence: float = 0.45) -> dict[str, Any]:
    kept: list[dict[str, Any]] = []
    last_seen: dict[tuple[Any, Any], float] = {}
    suppressed = 0
    for a in sorted(alerts, key=lambda x: float(x.get("ts", 0))):
        conf = float(a.get("confidence", 1.0))
        if conf < min_confidence:
            suppressed += 1
            continue
        key = (a.get("camera_id"), a.get("type"))
        ts = float(a.get("ts", 0))
        if key in last_seen and (ts - last_seen[key]) < cooldown_seconds:
            suppressed += 1
            continue
        last_seen[key] = ts
        kept.append(a)
    return {"input_count": len(alerts), "kept_count": len(kept), "suppressed_count": suppressed, "alerts": kept}


# 16. Automated Action Playbook Generator
_PLAYBOOKS: dict[str, list[str]] = {
    "intrusion": ["Verify live snapshot/clip", "Trigger active deterrence or call guard", "Export SHA-256 Evidence Pack"],
    "no_bill_cash_drawer_open": ["Match timestamp with cashier shift", "Reconcile till cash variance", "Review counter clip in Sync Replay"],
    "fire_detected": ["Trigger Panic Mode & evacuate zone", "Cut gas/electrical mains", "Call Fire Services (101)"],
    "fall_detected": ["Dispatch nearest floor staff immediately", "Check patient responsiveness", "Log incident case for clinical review"],
}


def generate_action_playbook(event_type: str) -> dict[str, Any]:
    steps = _PLAYBOOKS.get(event_type, ["Inspect snapshot & clip", "Assign to shift manager", "Mark thumbs up/down to train site accuracy"])
    return {"event_type": event_type, "next_actions": steps}


# 21. Edge Bandwidth & Storage Retention Estimator
def estimate_storage_and_bandwidth(
    cameras: int = 4,
    clip_seconds_per_event: int = 15,
    events_per_cam_per_day: int = 20,
    retention_days: int = 30,
) -> dict[str, Any]:
    # ~1.5 MB per 15s H.264 sub-stream clip
    mb_per_clip = 1.5 * (clip_seconds_per_event / 15.0)
    daily_mb = cameras * events_per_cam_per_day * mb_per_clip
    total_gb = round((daily_mb * retention_days) / 1024.0, 2)
    avg_kbps = round((daily_mb * 8192.0) / 86400.0, 1)
    return {
        "cameras": cameras,
        "retention_days": retention_days,
        "daily_upload_mb": round(daily_mb, 1),
        "total_storage_gb": total_gb,
        "avg_upload_kbps": avg_kbps,
    }


# 22. Blind-Spot & Coverage Gap Analyzer
def analyze_coverage_gaps(covered_zones: list[str], critical_zones: list[str] | None = None) -> dict[str, Any]:
    required = critical_zones or ["entrance", "billing_counter", "cash_drawer", "stockroom"]
    norm_cov = {z.strip().lower() for z in covered_zones}
    missing = [z for z in required if z.lower() not in norm_cov]
    score = round(((len(required) - len(missing)) / max(1, len(required))) * 100.0, 1)
    return {"coverage_score_pct": score, "missing_critical_zones": missing, "all_covered": len(missing) == 0}


# 25. Multi-Language Staff Onboarding Card
def build_staff_onboarding_card(org_name: str, lang: str = "en") -> dict[str, str]:
    l = (lang or "en").lower()
    if l == "ta":
        msg = f"{org_name}: கேமராக்கள் பாதுகாப்பு மற்றும் செயல்பாட்டு தரத்திற்காக மட்டுமே. முக அடையாளம் அல்லது தனிப்பட்ட மதிப்பீடு இல்லை."
    elif l == "hi":
        msg = f"{org_name}: कैमरे केवल सुरक्षा और सेवा गुणवत्ता के लिए हैं। कोई फेस रिकग्निशन या व्यक्तिगत स्कोरिंग नहीं की जाती।"
    else:
        l = "en"
        msg = f"{org_name}: Cameras are used strictly for safety, loss prevention, and SOP quality. No facial recognition or individual employee scoring is enabled."
    return {"language": l, "notice": msg}


# 26. AMC / Warranty Expiry Checker
def check_amc_expiry(days_remaining: int, alert_window_days: int = 30) -> dict[str, Any]:
    expiring_soon = days_remaining <= alert_window_days
    return {"days_remaining": days_remaining, "renewal_due": expiring_soon, "severity": "medium" if expiring_soon else "low"}


# 28. Peak-Hour Electricity & AC Schedule Optimizer
def optimize_energy_schedule(hourly_occupancy: dict[int, int]) -> dict[str, Any]:
    off_hours = [h for h in range(24) if hourly_occupancy.get(h, 0) == 0]
    est_savings_pct = round((len(off_hours) / 24.0) * 35.0, 1)
    return {"recommended_off_hours": off_hours, "estimated_bill_reduction_pct": est_savings_pct}
