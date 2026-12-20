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
