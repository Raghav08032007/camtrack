"""30 Major Retail Pain-Point Analytics Helpers (Loss Prevention, Inventory, CX, Ops, Summary)."""

from __future__ import annotations

from typing import Any


# 1. Sweethearting / Unscanned Item Detection
def check_sweethearting(items_passed_scanner: int, items_billed_pos: int) -> dict[str, Any]:
    unscanned = max(0, items_passed_scanner - items_billed_pos)
    return {"passed_scanner": items_passed_scanner, "billed_pos": items_billed_pos, "unscanned_items": unscanned, "alert_triggered": unscanned > 0, "severity": "high" if unscanned > 0 else "low"}


# 2. EAS / Security Tag Exit Bypass
def check_eas_bypass(exit_crossed: bool, tag_alarm_triggered: bool, receipt_verified: bool) -> dict[str, Any]:
    alert = exit_crossed and tag_alarm_triggered and not receipt_verified
    return {"alert_triggered": alert, "severity": "high" if alert else "low"}


# 3. Fake-Return / Refund Fraud Verifier
def verify_refund_presence(refund_issued: bool, customer_at_counter: bool, item_returned_visible: bool) -> dict[str, Any]:
    fraud_risk = refund_issued and (not customer_at_counter or not item_returned_visible)
    return {"refund_fraud_risk": fraud_risk, "severity": "high" if fraud_risk else "low"}


# 4. Staff Exit Bag-Check Audit
def audit_staff_bag_check(exiting_staff_with_bag: int, bag_checks_completed: int) -> dict[str, Any]:
    missed = max(0, exiting_staff_with_bag - bag_checks_completed)
    return {"missed_bag_checks": missed, "compliant": missed == 0}


# 5. Bottom-of-Basket (BOB) Unscanned Cart Check
def check_bottom_of_basket(lower_rack_items: int, scanned_heavy_items: int) -> dict[str, Any]:
    missed = max(0, lower_rack_items - scanned_heavy_items)
    return {"bob_missed_items": missed, "alert_triggered": missed > 0}


# 6. Price-Tag Swap / Re-Stickering Watch
def check_price_tag_swap(dwell_seconds: float, hand_manipulations: int) -> dict[str, Any]:
    suspect = dwell_seconds >= 40.0 and hand_manipulations >= 3
    return {"suspect_tag_swap": suspect, "severity": "medium" if suspect else "low"}


# 7. Safe-Drop / Cash-Skim Verification
def verify_safe_drop(till_cash_rupees: float, safe_drop_completed: bool, limit_rupees: float = 10000.0) -> dict[str, Any]:
    overdue = till_cash_rupees > limit_rupees and not safe_drop_completed
    return {"till_cash_rupees": till_cash_rupees, "safe_drop_overdue": overdue, "severity": "high" if overdue else "low"}


# 8. Back-Door Trash-Out Pilferage Alert
def check_trash_out_pilferage(outside_schedule: bool, heavy_opaque_bags: int) -> dict[str, Any]:
    alert = outside_schedule and heavy_opaque_bags > 0
    return {"pilferage_alert": alert, "heavy_opaque_bags": heavy_opaque_bags, "severity": "high" if alert else "low"}


# 9. Produce / Perishable Rotation Check
def check_produce_rotation(hours_since_rotation: float, max_hours: float = 4.0) -> dict[str, Any]:
    due = hours_since_rotation >= max_hours
    return {"rotation_due": due, "hours_since_rotation": hours_since_rotation}


# 10. Promo / End-Cap Display Compliance
def check_promo_display(display_occupied_pct: float, lighting_ok: bool) -> dict[str, Any]:
    compliant = display_occupied_pct >= 60.0 and lighting_ok
    return {"promo_compliant": compliant, "display_occupied_pct": display_occupied_pct}


# 11. Chiller / Freezer Door-Ajar Alert
def check_chiller_door(open_seconds: float, max_seconds: float = 90.0) -> dict[str, Any]:
    ajar = open_seconds >= max_seconds
    return {"door_ajar_alert": ajar, "open_seconds": open_seconds, "severity": "high" if ajar else "low"}


# 12. Aisle / Fire-Exit Cartons Blockage
def check_aisle_blockage(blocked_area_pct: float, max_pct: float = 25.0) -> dict[str, Any]:
    blocked = blocked_area_pct >= max_pct
    return {"aisle_blocked": blocked, "blocked_area_pct": blocked_area_pct, "severity": "medium" if blocked else "low"}


# 13. Supplier Return-Crate Credit Proof
def log_return_crate_proof(crates_returned: int, unit_rupees: float = 350.0) -> dict[str, Any]:
    return {"crates_returned": crates_returned, "credit_note_value_rupees": round(crates_returned * unit_rupees, 2)}


# 15. Auto-Reorder Trigger from Consecutive Shelf-Gaps
def check_auto_reorder(consecutive_empty_checks: int, threshold: int = 3) -> dict[str, Any]:
    return {"reorder_triggered": consecutive_empty_checks >= threshold, "consecutive_empty_checks": consecutive_empty_checks}


# 16. Fitting-Room / Trial-Room Item Count Audit
def audit_trial_room(items_in: int, items_out: int) -> dict[str, Any]:
    missing = max(0, items_in - items_out)
    return {"items_in": items_in, "items_out": items_out, "missing_items": missing, "alert_triggered": missing > 0, "severity": "high" if missing > 0 else "low"}


# 17. Priority / Senior-Citizen Queue Assist
def check_priority_queue(wait_seconds: float, priority_guest_detected: bool) -> dict[str, Any]:
    assist = priority_guest_detected and wait_seconds >= 90.0
    return {"assist_needed": assist, "wait_seconds": wait_seconds}


# 18. Busiest-Hour Conversion Funnel
def compute_conversion_funnel(entrances: int, aisle_dwellers: int, billed_customers: int) -> dict[str, Any]:
    conv = round((billed_customers / max(1, entrances)) * 100.0, 1)
    return {"entrances": entrances, "aisle_dwellers": aisle_dwellers, "billed_customers": billed_customers, "conversion_pct": conv}


# 19. Storefront Parking Bay Turnover
def check_parking_turnover(occupied_bays: int, total_bays: int, overstay_vehicles: int) -> dict[str, Any]:
    occ_pct = round((occupied_bays / max(1, total_bays)) * 100.0, 1)
    return {"occupancy_pct": occ_pct, "overstay_vehicles": overstay_vehicles, "overstay_alert": overstay_vehicles > 0}


# 20. Abandoned Trolley / Basket Locator
def check_abandoned_carts(stationary_minutes: list[float], max_min: float = 15.0) -> dict[str, Any]:
    abandoned = [m for m in stationary_minutes if m >= max_min]
    return {"abandoned_count": len(abandoned), "alert_triggered": len(abandoned) > 0}


# 21. Festival / Weekend Surge Counter Predictor
def predict_surge_counters(expected_footfall_per_hr: int, capacity_per_counter_per_hr: int = 25) -> dict[str, Any]:
    counters = max(1, (expected_footfall_per_hr + capacity_per_counter_per_hr - 1) // capacity_per_counter_per_hr)
    return {"expected_footfall_per_hr": expected_footfall_per_hr, "recommended_open_counters": counters}


# 26. Greet-at-Door Compliance
def check_greet_compliance(customer_entries: int, greeted_within_30s: int) -> dict[str, Any]:
    pct = round((greeted_within_30s / max(1, customer_entries)) * 100.0, 1)
    return {"greet_compliance_pct": pct, "needs_coaching": pct < 80.0}


# 27. Uniform & Apron Compliance
def check_uniform_compliance(staff_total: int, staff_in_uniform: int) -> dict[str, Any]:
    pct = round((staff_in_uniform / max(1, staff_total)) * 100.0, 1)
    return {"uniform_compliance_pct": pct, "compliant": pct >= 90.0}


# 28. Evening Cash-Up & Shutter Lock Proof
def verify_evening_lock(shutter_locked: bool, safe_locked: bool, store_empty: bool) -> dict[str, Any]:
    ok = shutter_locked and safe_locked and store_empty
    return {"evening_lock_verified": ok, "shutter_locked": shutter_locked, "safe_locked": safe_locked, "store_empty": store_empty}
