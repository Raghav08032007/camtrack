"""Owner-configurable rule evaluation over live camera observations only."""
from __future__ import annotations
import math
from datetime import timedelta
from backend.app.extensions import db
from backend.app.models import Event, OperationalRule, utcnow

METRICS = {
    "queue_depth": {"label": "People waiting", "unit": "people", "min": 1, "max": 500},
    "longest_wait_seconds": {"label": "Longest observed wait", "unit": "seconds", "min": 1, "max": 86400},
    "uncovered_queue": {"label": "Queue waiting with nobody in counter zone", "unit": "people", "min": 1, "max": 500},
    "exit_before_service_zone": {"label": "Potential missed service journey", "unit": "journeys", "min": 1, "max": 1},
}
FLOW_TYPES = {"service_observation", "service_journey"}


def live_flow(event):
    meta = event.meta_json or {}
    return event.type in FLOW_TYPES and meta.get("source") == "edge_onnx" and meta.get("schema") == "service_flow_v1"


def valid_number(value, low=0, high=86400):
    return type(value) in (int, float) and math.isfinite(value) and low <= value <= high


def validate_flow(kind, meta):
    if not isinstance(meta, dict) or meta.get("source") != "edge_onnx" or meta.get("schema") != "service_flow_v1":
        return False
    if kind == "service_observation":
        return (valid_number(meta.get("queue_depth"), 0, 500) and valid_number(meta.get("longest_wait_seconds"))
                and (meta.get("counter_zone_people") is None or valid_number(meta["counter_zone_people"], 0, 500)))
    return (meta.get("outcome") in {"service_zone_then_exit", "exit_before_service_zone", "unresolved"}
            and valid_number(meta.get("observed_duration_seconds"))
            and (meta.get("queue_wait_seconds") is None or valid_number(meta["queue_wait_seconds"])))


def evaluate_rules(event):
    if not live_flow(event):
        return []
    meta = event.meta_json
    now = utcnow()
    # Replayed offline events remain in reports but must not page an owner as live.
    if now - event.occurred_at > timedelta(seconds=60):
        return []
    values = {}
    if event.type == "service_observation":
        values = {"queue_depth": meta["queue_depth"], "longest_wait_seconds": meta["longest_wait_seconds"]}
        if meta.get("counter_zone_people") == 0:
            values["uncovered_queue"] = meta["queue_depth"]
    elif meta.get("outcome") == "exit_before_service_zone":
        values["exit_before_service_zone"] = 1
    alerts = []
    for rule in OperationalRule.query.filter_by(organization_id=event.organization_id, camera_id=event.camera_id, active=True).with_for_update().all():
        value = values.get(rule.metric)
        if value is None or value < rule.threshold:
            continue
        if rule.last_alert_at and now - rule.last_alert_at < timedelta(seconds=rule.cooldown_seconds):
            continue
        alert = Event(organization_id=event.organization_id, camera_id=event.camera_id, type="ops_watch_alert", severity="medium",
                      occurred_at=now, meta_json={"rule_id": rule.id, "requirement": rule.requirement, "metric": rule.metric,
                      "observed_value": value, "threshold": rule.threshold, "evidence_event_id": event.id, "source": "edge_onnx"})
        rule.last_alert_at = now
        db.session.add(alert)
        alerts.append(alert)
    return alerts


_DISALLOWED_PATTERNS = (
    ("face_recognition", ("face recognition", "facial recognition", "identify face", "who is this", "recognise staff", "recognize staff")),
    ("employee_scoring", ("employee score", "worker score", "staff score", "productivity score", "rate each worker", "rank employee", "rank staff")),
    ("emotion_or_suspicion", ("emotion", "suspicious", "suspicion", "stealing intent", "theft intent", "mood")),
    ("weapon_detection", ("weapon", "gun", "knife", "firearm")),
    ("cross_camera_reid", ("re-id", "reid", "track across cameras", "cross-camera tracking")),
)


def propose_rule_from_text(text: str) -> dict:
    """Deterministically map an owner requirement to a supported metric or reject disallowed requests."""
    import re
    cleaned = (text or "").strip()
    if len(cleaned) < 4:
        return {"supported": False, "reason": "Requirement text is too short to map to a monitoring condition."}
    lower = cleaned.lower()
    for code, phrases in _DISALLOWED_PATTERNS:
        if any(phrase in lower for phrase in phrases):
            return {
                "supported": False,
                "rejected_category": code,
                "reason": "Blocked by policy: CamTrack does not perform biometric identification, per-employee scoring, emotion/suspicion scoring, weapon detection, or cross-camera re-identification.",
            }

    # Extract first numeric value and optional time unit
    match = re.search(r"(\d+(?:\.\d+)?)\s*(min|minute|minutes|sec|second|seconds|people|person|customer|customers)?", lower)
    raw_num = float(match.group(1)) if match else None
    unit = (match.group(2) or "") if match else ""

    if any(k in lower for k in ("uncovered", "unattended", "nobody at counter", "no staff", "no waiter", "unstaffed", "empty counter")):
        metric = "uncovered_queue"
        threshold = max(1, min(METRICS[metric]["max"], int(raw_num) if raw_num is not None else 1))
    elif any(k in lower for k in ("walk away", "walks away", "walk-away", "walked out", "left without", "abandoned", "exit before", "missed")):
        metric = "exit_before_service_zone"
        threshold = max(1, min(METRICS[metric]["max"], int(raw_num) if raw_num is not None else 1))
    elif (
        unit in ("people", "person", "customer", "customers")
        or (any(k in lower for k in ("queue", "line", "crowd")) and not unit.startswith(("min", "sec")))
    ):
        metric = "queue_depth"
        threshold = max(1, min(METRICS[metric]["max"], int(raw_num) if raw_num is not None else 3))
    elif any(k in lower for k in ("wait", "waiting", "delay", "slow", "minute", "minutes", "second", "seconds")):
        metric = "longest_wait_seconds"
        if raw_num is not None:
            seconds = int(raw_num * 60) if unit.startswith("min") else int(raw_num)
        else:
            seconds = 120
        threshold = max(METRICS[metric]["min"], min(METRICS[metric]["max"], seconds))
    else:
        return {
            "supported": False,
            "reason": "Could not map requirement to a supported camera KPI (wait time, queue depth, uncovered counter, or exit before service). Choose a measurable condition manually.",
        }

    meta = METRICS[metric]
    return {
        "supported": True,
        "requirement": cleaned[:300],
        "metric": metric,
        "metric_label": meta["label"],
        "unit": meta["unit"],
        "threshold": threshold,
        "cooldown_seconds": 300,
        "required_zones": ["queue", "service", "exit", "counter"] if metric == "uncovered_queue" else ["queue", "service", "exit"],
    }


def correlate_orders_with_observations(orders: list, observations: list, tolerance_seconds: int = 60) -> dict:
    """Match imported POS/KDS order timestamps with nearby counter-zone camera observations for human review."""
    obs_rows = []
    for ev in observations:
        ts = getattr(ev, "occurred_at", None)
        if ts is None:
            continue
        meta = getattr(ev, "meta_json", None) or {}
        obs_rows.append((ts, int(meta.get("counter_zone_people", 0)), int(meta.get("queue_depth", 0))))

    matched = []
    needs_review = []
    for order in orders:
        ts = getattr(order, "delivered_at", None) or getattr(order, "accepted_at", None)
        if ts is None:
            continue
        best = None
        best_delta = None
        for obs_ts, counter_people, queue_depth in obs_rows:
            delta = abs((obs_ts - ts).total_seconds())
            if delta <= tolerance_seconds and (best_delta is None or delta < best_delta):
                best_delta = delta
                best = (obs_ts, counter_people, queue_depth)

        delivered_at = getattr(order, "delivered_at", None)
        accepted_at = getattr(order, "accepted_at", None)
        delivery_seconds = (
            round((delivered_at - accepted_at).total_seconds(), 1)
            if delivered_at is not None and accepted_at is not None
            else getattr(order, "delivery_seconds", None)
        )
        entry = {
            "order_id": getattr(order, "order_id", None) or getattr(order, "order_ref", ""),
            "delivered_at": ts.isoformat(),
            "delivery_seconds": delivery_seconds,
        }
        if best is not None and best[1] > 0:
            entry.update({"counter_people": best[1], "queue_depth": best[2], "time_delta_seconds": round(best_delta, 1), "status": "matched"})
            matched.append(entry)
        else:
            entry.update({
                "counter_people": best[1] if best is not None else None,
                "queue_depth": best[2] if best is not None else None,
                "time_delta_seconds": round(best_delta, 1) if best_delta is not None else None,
                "status": "needs_review",
            })
            needs_review.append(entry)

    return {
        "total_orders": len(matched) + len(needs_review),
        "matched_count": len(matched),
        "needs_review_count": len(needs_review),
        "matched_orders": matched[:20],
        "needs_review_orders": needs_review[:20],
        "tolerance_seconds": tolerance_seconds,
        "note": "Correlation matches POS/KDS timestamps against anonymous counter-zone presence for human review; it does not identify individual staff.",
    }


def suggest_rule_tuning(rule: OperationalRule, feedback_events: list) -> dict:
    """Compute real feedback counts for a rule and suggest conservative threshold/cooldown tuning."""
    meta = METRICS.get(rule.metric, {"min": 1, "max": 86400, "unit": "units", "label": rule.metric})
    useful = 0
    false_alarm = 0
    unrated = 0
    for ev in feedback_events:
        fb = (getattr(ev, "feedback", None) or "").strip().lower()
        if fb in ("useful", "tp", "up", "true_positive", "real"):
            useful += 1
        elif fb in ("false_alarm", "fp", "down", "false_positive", "noise"):
            false_alarm += 1
        else:
            unrated += 1

    rated = useful + false_alarm
    false_rate = round((false_alarm / rated) * 100.0, 1) if rated > 0 else None
    suggested_threshold = rule.threshold
    suggested_cooldown = rule.cooldown_seconds
    action = "keep"
    reason = "Insufficient rated alerts yet. Mark alerts as useful or false alarm to unlock tuning suggestions."

    if rated >= 2 and false_rate is not None and false_rate >= 50.0:
        bumped = max(rule.threshold + 1, int(round(rule.threshold * 1.25)))
        suggested_threshold = min(meta["max"], bumped)
        suggested_cooldown = min(86400, max(rule.cooldown_seconds, rule.cooldown_seconds * 2))
        action = "relax"
        reason = f"{false_alarm}/{rated} rated alerts ({false_rate}%) were marked false alarms. Consider raising the threshold or cooldown."
    elif rated >= 2:
        action = "keep"
        reason = f"{useful}/{rated} rated alerts were marked useful ({false_rate}% false alarm rate). Current settings are performing well."

    return {
        "rule_id": rule.id,
        "camera_id": rule.camera_id,
        "metric": rule.metric,
        "metric_label": meta["label"],
        "unit": meta["unit"],
        "current_threshold": rule.threshold,
        "current_cooldown_seconds": rule.cooldown_seconds,
        "suggested_threshold": suggested_threshold,
        "suggested_cooldown_seconds": suggested_cooldown,
        "action": action,
        "reason": reason,
        "feedback": {"useful": useful, "false_alarm": false_alarm, "unrated": unrated, "false_alarm_pct": false_rate},
    }


