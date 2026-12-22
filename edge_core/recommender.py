"""Phase 5: Metric Catalogue (with honesty reliability grades), Onboarding Quiz Recommender & Location Templates."""
from __future__ import annotations

from typing import Any

# Every metric starts at EXPERIMENTAL or DISABLED until measured on real business footage.
METRIC_CATALOGUE: list[dict[str, Any]] = [
    {
        "id": "in_out_footfall",
        "name": "Entry / Exit Footfall & Peak Hours",
        "verticals": ["retail", "restaurant", "industrial"],
        "reliability_grade": "EXPERIMENTAL",
        "input_source": "tracker",
        "requires_zones": ["line"],
        "placement_requirements": "Mount angled toward doorway; avoid top-down occlusion.",
        "known_limits": "Single-camera line-cross only; crowd precision not yet measured on real shop footage.",
    },
    {
        "id": "zone_intrusion",
        "name": "Restricted Zone & After-Hours Entry",
        "verticals": ["retail", "restaurant", "industrial"],
        "reliability_grade": "EXPERIMENTAL",
        "input_source": "detector",
        "requires_zones": ["intrusion"],
        "placement_requirements": "Clear view of restricted bay/cashier/shutter.",
        "known_limits": "Depends on night/IR visibility; false-alert rate on real sites pending.",
    },
    {
        "id": "queue_length_wait",
        "name": "Queue Length & Wait Time",
        "verticals": ["retail", "restaurant"],
        "reliability_grade": "EXPERIMENTAL",
        "input_source": "tracker",
        "requires_zones": ["queue", "service", "exit"],
        "placement_requirements": "Uninterrupted view covering queue, service point, and exit.",
        "known_limits": "Track loss in heavy crowds marks journeys as unresolved rather than walk-aways.",
    },
    {
        "id": "counter_staffed_time",
        "name": "Counter Staffed vs. Unstaffed Duration",
        "verticals": ["retail", "restaurant"],
        "reliability_grade": "EXPERIMENTAL",
        "input_source": "detector",
        "requires_zones": ["counter"],
        "placement_requirements": "Staff counter polygon visible without shelf obstruction.",
        "known_limits": "Measures anonymous zone presence only, never employee identity or performance.",
    },
    {
        "id": "walkaway_proxy",
        "name": "Potential Missed-Service (Exit Before Service)",
        "verticals": ["retail", "restaurant"],
        "reliability_grade": "EXPERIMENTAL",
        "input_source": "tracker",
        "requires_zones": ["queue", "service", "exit"],
        "placement_requirements": "Single camera showing both queue and exit.",
        "known_limits": "Proxy estimate from zone transitions; excludes lost/occluded tracks.",
    },
    {
        "id": "dwell_loitering",
        "name": "Aisle / Zone Dwell & Loitering",
        "verticals": ["retail", "restaurant", "industrial"],
        "reliability_grade": "EXPERIMENTAL",
        "input_source": "tracker",
        "requires_zones": ["dwell"],
        "placement_requirements": "Consistent framing of aisle or perimeter bay.",
        "known_limits": "Stationary occlusion may reset track ID.",
    },
    {
        "id": "camera_health",
        "name": "Camera Health (Offline, Dark/Blocked, Blurred, Moved)",
        "verticals": ["retail", "restaurant", "industrial"],
        "reliability_grade": "EXPERIMENTAL",
        "input_source": "frame",
        "requires_zones": [],
        "placement_requirements": "Any connected RTSP stream.",
        "known_limits": "Thresholds tuned on sample clips; site lighting may need per-camera adjustment.",
    },
    {
        "id": "pos_counter_correlation",
        "name": "POS / KDS Order vs. Counter Activity Correlation",
        "verticals": ["retail", "restaurant"],
        "reliability_grade": "EXPERIMENTAL",
        "input_source": "pos_csv",
        "requires_zones": ["counter"],
        "placement_requirements": "POS CSV/webhook export + counter-zone camera.",
        "known_limits": "Human-review exception matching only; never issues automated theft verdicts.",
    },
    {
        "id": "vehicle_gate_dwell",
        "name": "Gate Vehicle In/Out & Loading Dwell",
        "verticals": ["industrial"],
        "reliability_grade": "EXPERIMENTAL",
        "input_source": "detector",
        "requires_zones": ["line", "dwell"],
        "placement_requirements": "Clear view of loading gate or dock apron.",
        "known_limits": "Plate OCR accuracy unmeasured; relies on vehicle bounding-box tracking.",
    },
    {
        "id": "ppe_helmet_vest_heuristic",
        "name": "PPE Helmet / Vest Heuristic Check",
        "verticals": ["industrial"],
        "reliability_grade": "EXPERIMENTAL",
        "input_source": "frame",
        "requires_zones": [],
        "placement_requirements": "Well-lit factory floor >= 720p.",
        "known_limits": "HSV colour heuristic only, not a trained PPE detector.",
    },
    {
        "id": "fire_smoke_hint",
        "name": "Visual Fire / Smoke Early Hint",
        "verticals": ["retail", "restaurant", "industrial"],
        "reliability_grade": "EXPERIMENTAL",
        "input_source": "frame",
        "requires_zones": [],
        "placement_requirements": "Unobstructed view; avoid flickering neon or stove glare.",
        "known_limits": "Colour/motion heuristic only. Never a life-safety fire alarm.",
    },
    {
        "id": "fall_hint_assistive",
        "name": "Assistive Fall Aspect-Ratio Hint",
        "verticals": ["retail", "restaurant", "industrial"],
        "reliability_grade": "EXPERIMENTAL",
        "input_source": "detector",
        "requires_zones": [],
        "placement_requirements": "Side/angled view where standing vs. horizontal posture differs.",
        "known_limits": "Bounding-box heuristic only. Not medical-grade.",
    },
]

LOCATION_TEMPLATES: dict[str, dict[str, Any]] = {
    "in_tn": {
        "id": "in_tn",
        "label": "Tamil Nadu, India (தமிழ் / EN)",
        "country": "IN",
        "language": "ta",
        "timezone": "Asia/Kolkata",
        "business_hours": {"open_hour": 8, "close_hour": 22},
        "quiet_hours_start": 23,
        "quiet_hours_end": 7,
        "after_hours_rule": {"start_hour": 22, "end_hour": 8},
    },
    "in_north": {
        "id": "in_north",
        "label": "North / Central India (हिन्दी / EN)",
        "country": "IN",
        "language": "hi",
        "timezone": "Asia/Kolkata",
        "business_hours": {"open_hour": 9, "close_hour": 22},
        "quiet_hours_start": 23,
        "quiet_hours_end": 7,
        "after_hours_rule": {"start_hour": 22, "end_hour": 9},
    },
    "in_en": {
        "id": "in_en",
        "label": "India Metro (English)",
        "country": "IN",
        "language": "en",
        "timezone": "Asia/Kolkata",
        "business_hours": {"open_hour": 9, "close_hour": 21},
        "quiet_hours_start": 22,
        "quiet_hours_end": 7,
        "after_hours_rule": {"start_hour": 21, "end_hour": 9},
    },
    "global_en": {
        "id": "global_en",
        "label": "Global Standard (English, UTC)",
        "country": "GLOBAL",
        "language": "en",
        "timezone": "UTC",
        "business_hours": {"open_hour": 8, "close_hour": 20},
        "quiet_hours_start": 21,
        "quiet_hours_end": 7,
        "after_hours_rule": {"start_hour": 20, "end_hour": 8},
    },
}

_GOAL_BOOSTS: dict[str, set[str]] = {
    "queue_wait": {"queue_length_wait", "walkaway_proxy", "counter_staffed_time"},
    "footfall": {"in_out_footfall", "dwell_loitering"},
    "after_hours": {"zone_intrusion", "camera_health"},
    "staff_coverage": {"counter_staffed_time", "queue_length_wait"},
    "pos_audit": {"pos_counter_correlation", "counter_staffed_time"},
    "safety_gate": {"vehicle_gate_dwell", "ppe_helmet_vest_heuristic", "fire_smoke_hint", "fall_hint_assistive"},
}

_LOCATION_BOOSTS: dict[str, set[str]] = {
    "entrance": {"in_out_footfall", "zone_intrusion", "dwell_loitering"},
    "counter": {"queue_length_wait", "counter_staffed_time", "walkaway_proxy", "pos_counter_correlation"},
    "dining": {"queue_length_wait", "dwell_loitering", "fall_hint_assistive"},
    "gate_dock": {"vehicle_gate_dwell", "zone_intrusion", "in_out_footfall"},
}


def recommend_metrics_quiz(
    business_type: str = "retail",
    goals: list[str] | None = None,
    camera_location: str = "counter",
    lighting: str = "good",
    has_pos_csv: bool = False,
    placement_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Recommend 5 to 8 measurable metrics based on business type, goals, camera placement, and lighting."""
    btype = (business_type or "retail").strip().lower()
    if btype in ("factory", "warehouse"):
        btype = "industrial"
    if btype not in ("retail", "restaurant", "industrial"):
        btype = "retail"

    goal_set = {str(g).strip().lower() for g in (goals or [])}
    loc_key = (camera_location or "counter").strip().lower()

    scored: list[tuple[int, dict[str, Any]]] = []
    for item in METRIC_CATALOGUE:
        if btype not in item["verticals"]:
            continue
        score = 10
        mid = item["id"]
        if mid in ("camera_health", "zone_intrusion"):
            score += 5
        for g in goal_set:
            if mid in _GOAL_BOOSTS.get(g, set()):
                score += 15
        if mid in _LOCATION_BOOSTS.get(loc_key, set()):
            score += 12
        if mid == "pos_counter_correlation":
            score += 20 if has_pos_csv else -8
        scored.append((score, item))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    # Guarantee 5..8 recommendations when catalog permits
    selected = [item for _, item in scored[:8]]
    if len(selected) < 5:
        selected = [item for _, item in scored[:5]]

    warnings: list[str] = []
    if lighting == "low_light":
        warnings.append("Low-light scene selected: enable camera IR night mode and verify false-alert rate on night clips.")
    if placement_result:
        if placement_result.get("placement_score", 100) < 60:
            warnings.append(
                f"Placement check scored {placement_result['placement_score']}/100 ({placement_result.get('verdict')}): "
                + "; ".join(placement_result.get("advice") or [])
            )
    elif camera_location:
        warnings.append("Run a camera-placement check on a live snapshot or uploaded image to verify angle, brightness, and sharpness.")

    return {
        "business_type": btype,
        "recommended_count": len(selected),
        "recommended_metrics": selected,
        "placement_check": placement_result,
        "warnings": warnings,
        "honesty_note": "All recommended metrics start at EXPERIMENTAL until measured on real footage from your site.",
    }
