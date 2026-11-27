"""Phase 20: 30 Major Retail Pain-Point Endpoints (Loss Prevention, Inventory, CX, Ops, Summaries)."""

from datetime import datetime, timedelta, timezone
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.models import Camera, Event, Organization, PosException, Site
from edge_core.retail30_pack import (
    audit_staff_bag_check,
    audit_trial_room,
    check_abandoned_carts,
    check_aisle_blockage,
    check_auto_reorder,
    check_bottom_of_basket,
    check_chiller_door,
    check_eas_bypass,
    check_greet_compliance,
    check_parking_turnover,
    check_price_tag_swap,
    check_priority_queue,
    check_produce_rotation,
    check_promo_display,
    check_sweethearting,
    check_trash_out_pilferage,
    check_uniform_compliance,
    compute_conversion_funnel,
    log_return_crate_proof,
    predict_surge_counters,
    verify_evening_lock,
    verify_refund_presence,
    verify_safe_drop,
)

retail30_bp = Blueprint("retail30", __name__, url_prefix="/api/retail30")


def _org_id() -> int:
    return int(get_jwt()["org_id"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# 1-8: Loss Prevention & Cash Integrity
@retail30_bp.post("/pos/sweethearting")
@jwt_required()
def r30_sweethearting():
    p = request.get_json(silent=True) or {}
    return jsonify(check_sweethearting(int(p.get("items_passed_scanner", 5)), int(p.get("items_billed_pos", 4))))


@retail30_bp.post("/lp/eas-bypass")
@jwt_required()
def r30_eas_bypass():
    p = request.get_json(silent=True) or {}
    return jsonify(check_eas_bypass(bool(p.get("exit_crossed", True)), bool(p.get("tag_alarm_triggered", True)), bool(p.get("receipt_verified", False))))


@retail30_bp.post("/pos/refund-verify")
@jwt_required()
def r30_refund_verify():
    p = request.get_json(silent=True) or {}
    return jsonify(verify_refund_presence(bool(p.get("refund_issued", True)), bool(p.get("customer_at_counter", False)), bool(p.get("item_returned_visible", False))))


@retail30_bp.post("/lp/staff-exit-audit")
@jwt_required()
def r30_staff_exit():
    p = request.get_json(silent=True) or {}
    return jsonify(audit_staff_bag_check(int(p.get("exiting_staff_with_bag", 3)), int(p.get("bag_checks_completed", 3))))


@retail30_bp.post("/lp/bob-check")
@jwt_required()
def r30_bob():
    p = request.get_json(silent=True) or {}
    return jsonify(check_bottom_of_basket(int(p.get("lower_rack_items", 2)), int(p.get("scanned_heavy_items", 1))))


@retail30_bp.post("/lp/tag-swap")
@jwt_required()
def r30_tag_swap():
    p = request.get_json(silent=True) or {}
    return jsonify(check_price_tag_swap(float(p.get("dwell_seconds", 45)), int(p.get("hand_manipulations", 4))))


@retail30_bp.post("/pos/safe-drop")
@jwt_required()
def r30_safe_drop():
    p = request.get_json(silent=True) or {}
    return jsonify(verify_safe_drop(float(p.get("till_cash_rupees", 14000)), bool(p.get("safe_drop_completed", False))))


@retail30_bp.post("/lp/trash-out")
@jwt_required()
def r30_trash_out():
    p = request.get_json(silent=True) or {}
    return jsonify(check_trash_out_pilferage(bool(p.get("outside_schedule", True)), int(p.get("heavy_opaque_bags", 2))))


# 9-15: Inventory & Merchandising
@retail30_bp.post("/inv/produce-rotation")
@jwt_required()
def r30_produce():
    p = request.get_json(silent=True) or {}
    return jsonify(check_produce_rotation(float(p.get("hours_since_rotation", 5.0))))


@retail30_bp.post("/inv/promo-display")
@jwt_required()
def r30_promo():
    p = request.get_json(silent=True) or {}
    return jsonify(check_promo_display(float(p.get("display_occupied_pct", 80.0)), bool(p.get("lighting_ok", True))))


@retail30_bp.post("/inv/chiller-door")
@jwt_required()
def r30_chiller():
    p = request.get_json(silent=True) or {}
    return jsonify(check_chiller_door(float(p.get("open_seconds", 110.0))))


@retail30_bp.post("/inv/aisle-blockage")
@jwt_required()
def r30_aisle_block():
    p = request.get_json(silent=True) or {}
    return jsonify(check_aisle_blockage(float(p.get("blocked_area_pct", 30.0))))


@retail30_bp.post("/inv/return-crate")
@jwt_required()
def r30_return_crate():
    p = request.get_json(silent=True) or {}
    return jsonify(log_return_crate_proof(int(p.get("crates_returned", 4)), float(p.get("unit_rupees", 350.0))))


@retail30_bp.get("/inv/shrink-hotspot")
@jwt_required()
def r30_shrink_hotspot():
    org_id = _org_id()
    events = Event.query.filter_by(organization_id=org_id).order_by(Event.occurred_at.desc()).limit(200).all()
    counts: dict[int, int] = {}
    for e in events:
        if e.severity == "high":
            counts[e.camera_id] = counts.get(e.camera_id, 0) + 1
    top = [{"camera_id": cid, "high_risk_events": cnt} for cid, cnt in sorted(counts.items(), key=lambda x: -x[1])[:3]]
    return jsonify({"hotspots": top})


@retail30_bp.post("/inv/auto-reorder")
@jwt_required()
def r30_auto_reorder():
    p = request.get_json(silent=True) or {}
    return jsonify(check_auto_reorder(int(p.get("consecutive_empty_checks", 3))))


# 16-21: Customer Experience & Conversion
@retail30_bp.post("/cx/trial-room")
@jwt_required()
def r30_trial_room():
    p = request.get_json(silent=True) or {}
    return jsonify(audit_trial_room(int(p.get("items_in", 4)), int(p.get("items_out", 3))))


@retail30_bp.post("/cx/priority-queue")
@jwt_required()
def r30_priority_queue():
    p = request.get_json(silent=True) or {}
    return jsonify(check_priority_queue(float(p.get("wait_seconds", 120)), bool(p.get("priority_guest_detected", True))))


@retail30_bp.post("/cx/conversion-funnel")
@jwt_required()
def r30_funnel():
    p = request.get_json(silent=True) or {}
    return jsonify(compute_conversion_funnel(int(p.get("entrances", 100)), int(p.get("aisle_dwellers", 65)), int(p.get("billed_customers", 42))))


@retail30_bp.post("/cx/parking-turnover")
@jwt_required()
def r30_parking():
    p = request.get_json(silent=True) or {}
    return jsonify(check_parking_turnover(int(p.get("occupied_bays", 8)), int(p.get("total_bays", 10)), int(p.get("overstay_vehicles", 1))))


@retail30_bp.post("/cx/abandoned-cart")
@jwt_required()
def r30_abandoned_cart():
    p = request.get_json(silent=True) or {}
    return jsonify(check_abandoned_carts([float(x) for x in (p.get("stationary_minutes") or [5, 22])]))


@retail30_bp.post("/cx/surge-predictor")
@jwt_required()
def r30_surge():
    p = request.get_json(silent=True) or {}
    return jsonify(predict_surge_counters(int(p.get("expected_footfall_per_hr", 80))))


# 22-30: Store Ops, Summarization & Highlights
@retail30_bp.get("/summary/manager-scorecard")
@jwt_required()
def r30_manager_scorecard():
    org_id = _org_id()
    high_cnt = Event.query.filter_by(organization_id=org_id, severity="high").count()
    score = max(0, 100 - high_cnt * 5)
    return jsonify({"manager_score": score, "high_severity_events": high_cnt})


@retail30_bp.get("/summary/highlights")
@jwt_required()
def r30_highlights():
    org_id = _org_id()
    events = Event.query.filter_by(organization_id=org_id).order_by(Event.occurred_at.desc()).limit(50).all()
    w = {"high": 3, "medium": 2, "low": 1}
    top5 = sorted(events, key=lambda e: w.get(e.severity, 1), reverse=True)[:5]
    return jsonify({"highlights": [e.to_dict() for e in top5]})


@retail30_bp.get("/summary/loss-breakdown")
@jwt_required()
def r30_loss_breakdown():
    org_id = _org_id()
    pos_rs = sum(p.amount_rupees for p in PosException.query.filter_by(organization_id=org_id).all())
    walkaways = Event.query.filter_by(organization_id=org_id, type="queue_walkaway").count() * 250
    concealments = Event.query.filter_by(organization_id=org_id, type="concealment_suspect").count() * 450
    return jsonify({"pos_rupees": round(pos_rs, 2), "walkaway_rupees": walkaways, "concealment_rupees": concealments, "total_rupees": round(pos_rs + walkaways + concealments, 2)})


@retail30_bp.get("/summary/store-leaderboard")
@jwt_required()
def r30_store_leaderboard():
    org_id = _org_id()
    sites = Site.query.filter_by(organization_id=org_id).all()
    board = [{"site_id": s.id, "site_name": s.name, "pos_exceptions": PosException.query.filter_by(organization_id=org_id, site_id=s.id).count()} for s in sites]
    board.sort(key=lambda x: x["pos_exceptions"])
    return jsonify({"leaderboard": board})


@retail30_bp.post("/ops/greet-compliance")
@jwt_required()
def r30_greet():
    p = request.get_json(silent=True) or {}
    return jsonify(check_greet_compliance(int(p.get("customer_entries", 50)), int(p.get("greeted_within_30s", 42))))


@retail30_bp.post("/ops/uniform-check")
@jwt_required()
def r30_uniform():
    p = request.get_json(silent=True) or {}
    return jsonify(check_uniform_compliance(int(p.get("staff_total", 10)), int(p.get("staff_in_uniform", 9))))


@retail30_bp.post("/ops/evening-lock")
@jwt_required()
def r30_evening_lock():
    p = request.get_json(silent=True) or {}
    return jsonify(verify_evening_lock(bool(p.get("shutter_locked", True)), bool(p.get("safe_locked", True)), bool(p.get("store_empty", True))))


@retail30_bp.get("/summary/monthly-loss-report")
@jwt_required()
def r30_monthly_loss():
    org_id = _org_id()
    since = _utcnow() - timedelta(days=30)
    pos_rs = sum(p.amount_rupees for p in PosException.query.filter(PosException.organization_id == org_id, PosException.occurred_at >= since).all())
    return jsonify({"period_days": 30, "pos_exceptions_rupees": round(pos_rs, 2), "audit_ready": True})


@retail30_bp.get("/summary/morning-brief")
@jwt_required()
def r30_morning_brief():
    org = db.session.get(Organization, _org_id())
    lang = (request.args.get("lang") or "en").strip().lower()
    name = org.name if org else "Retail Store"
    if lang == "ta":
        brief = f"{name} காலை சுருக்கம்: அனைத்து கவுண்டர்கள் மற்றும் அலமாரிகள் கண்காணிக்கப்படுகின்றன."
    elif lang == "hi":
        brief = f"{name} सुबह की रिपोर्ट: सभी काउंटर और शेल्फ की निगरानी सक्रिय है।"
    else:
        lang = "en"
        brief = f"{name} Morning Brief: All retail counters, shelves, and POS exceptions are monitored."
    return jsonify({"language": lang, "brief": brief})
