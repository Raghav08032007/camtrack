"""Phase 4: one catalogue of what CamTrack measures, for rules, alerts, reports and the assistant.

Each entry is an event type the system really produces (edge analyzers in edge-agent/analyzers.py, or the
server), with a plain definition, the unit it is counted in, where it comes from, the measured values a rule may
put a threshold on, and the feature in features.yaml whose status says how far it can be trusted. The status is
read from features.yaml, so it never drifts from the test evidence.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import yaml

FEATURES_FILE = Path(__file__).resolve().parents[2] / "features.yaml"

METRICS: list[dict[str, Any]] = [
    {"id": "intrusion", "label": "Someone in a watched area", "unit": "alerts",
     "definition": "A person or vehicle was inside a zone of type 'intrusion' while the zone was active.",
     "source": "Shop PC: person/vehicle detector + tracker, intrusion zone", "feature": "zones_and_line_cross",
     "default_severity": "high",
     "fields": [{"id": "count", "label": "People or vehicles in the zone", "unit": "people"}]},
    {"id": "after_hours", "label": "Movement after hours", "unit": "alerts",
     "definition": "A person or vehicle was inside an 'after hours' zone outside its open hours.",
     "source": "Shop PC: detector + tracker, after-hours zone and its schedule", "feature": "zones_and_line_cross",
     "default_severity": "high",
     "fields": [{"id": "count", "label": "People or vehicles in the zone", "unit": "people"}]},
    {"id": "line_cross", "label": "Crossed a counting line", "unit": "crossings",
     "definition": "A tracked person crossed a counting line (in or out).",
     "source": "Shop PC: tracker, line zone", "feature": "zones_and_line_cross", "default_severity": "low",
     "fields": [{"id": "hourly_count", "label": "Crossings so far this hour", "unit": "crossings"}]},
    {"id": "loitering", "label": "Someone waiting too long", "unit": "alerts",
     "definition": "One tracked person stayed in a loitering zone longer than the zone's limit.",
     "source": "Shop PC: tracker, loitering zone", "feature": "zones_and_line_cross", "default_severity": "medium",
     "fields": [{"id": "dwell_seconds", "label": "Time in the zone", "unit": "seconds"}]},
    {"id": "queue_surge", "label": "Long queue", "unit": "alerts",
     "definition": "The queue zone held at least its configured number of people, or someone waited too long.",
     "source": "Shop PC: tracker, queue zone", "feature": "operational_service_monitor", "default_severity": "medium",
     "fields": [{"id": "queue_length", "label": "People in the queue", "unit": "people"}]},
    {"id": "queue_walkaway", "label": "Customer left the queue", "unit": "alerts",
     "definition": "A tracked person left the queue zone through the exit without reaching the service zone.",
     "source": "Shop PC: tracker, queue/service/exit zones", "feature": "operational_service_monitor",
     "default_severity": "medium",
     "fields": [{"id": "count", "label": "People who left", "unit": "people"}]},
    {"id": "counter_unstaffed", "label": "Counter left unstaffed", "unit": "alerts",
     "definition": "Nobody was seen in the counter zone for longer than its limit.",
     "source": "Shop PC: detector, counter zone", "feature": "operational_service_monitor",
     "default_severity": "medium",
     "fields": [{"id": "unstaffed_seconds", "label": "Time without staff", "unit": "seconds"}]},
    {"id": "ops_watch_alert", "label": "Service watch alert", "unit": "alerts",
     "definition": "A service measurement (queue, wait, staffing) crossed the threshold an owner set.",
     "source": "Server: owner's service watch rule over the shop PC's queue observations",
     "feature": "operational_service_monitor", "default_severity": "medium",
     "fields": [{"id": "observed_value", "label": "Measured value", "unit": "as set in the watch rule"}]},
    {"id": "vehicle_gate_entry", "label": "Vehicle at the gate", "unit": "vehicles",
     "definition": "A tracked vehicle entered a gate zone.",
     "source": "Shop PC: vehicle detector + tracker, gate zone", "feature": "industrial_gate_pack",
     "default_severity": "low", "fields": []},
    {"id": "vehicle_gate_dwell", "label": "Vehicle waiting at the gate", "unit": "alerts",
     "definition": "A tracked vehicle stayed in a gate zone longer than its limit.",
     "source": "Shop PC: vehicle detector + tracker, gate zone", "feature": "industrial_gate_pack",
     "default_severity": "medium",
     "fields": [{"id": "dwell_seconds", "label": "Time at the gate", "unit": "seconds"}]},
    {"id": "vehicle_watchlist_match", "label": "Watch-list vehicle at the gate", "unit": "alerts",
     "definition": "A plate read at the gate matched a plate the owner put on the watch list.",
     "source": "Server: plate read by the shop PC's plate reader (none installed yet) + owner's watch list",
     "feature": "vehicle_intelligence", "default_severity": "high", "fields": []},
    {"id": "camera_health", "label": "Camera picture problem", "unit": "notices",
     "definition": "The camera's picture turned dark, blurred, blocked or moved (checked every 30 s).",
     "source": "Shop PC: picture health check", "feature": "camera_connection_wizard", "default_severity": "medium",
     "fields": []},
    {"id": "camera_dark_blocked", "label": "Camera dark or blocked", "unit": "notices",
     "definition": "The picture's average brightness fell below the dark limit.",
     "source": "Shop PC: picture health check", "feature": "camera_connection_wizard", "default_severity": "medium",
     "fields": [{"id": "mean_luma", "label": "Average brightness (0-255)", "unit": "brightness"}]},
    {"id": "camera_blurred", "label": "Camera picture blurred", "unit": "notices",
     "definition": "The picture's sharpness fell below the blur limit.",
     "source": "Shop PC: picture health check", "feature": "camera_connection_wizard", "default_severity": "medium",
     "fields": []},
    {"id": "camera_moved", "label": "Camera was moved", "unit": "notices",
     "definition": "The picture changed much more than usual against the camera's reference view.",
     "source": "Shop PC: picture health check", "feature": "camera_connection_wizard", "default_severity": "medium",
     "fields": []},
    {"id": "fire_smoke_experimental", "label": "Possible smoke or fire (experimental)", "unit": "alerts",
     "definition": "At least 3% of the picture (configurable) had flame-like colours (orange-red, bright, saturated). "
                   "A colour check only; it does not see smoke and is not a certified fire detector.",
     "source": "Shop PC: colour heuristic", "feature": "fire_smoke_heuristic", "default_severity": "high",
     "fields": [{"id": "flame_pixel_ratio", "label": "Share of flame-coloured picture", "unit": "fraction"}]},
    {"id": "fall_assistive_experimental", "label": "Possible fall (experimental)", "unit": "alerts",
     "definition": "A tracked person's box was at least 1.25 times wider than tall (lying shape). Assistive hint "
                   "only; someone bending or sitting low can trigger it.",
     "source": "Shop PC: tracker box shape heuristic", "feature": "fall_hint_assistive", "default_severity": "high",
     "fields": [{"id": "aspect_ratio", "label": "Box width / height", "unit": "ratio"}]},
    {"id": "test_alert", "label": "Test alert", "unit": "alerts",
     "definition": "A test sent on purpose (setup check or soak test). Never a detection.",
     "source": "Owner or soak test", "feature": None, "default_severity": "low", "fields": []},
]

_BY_ID = {m["id"]: m for m in METRICS}


@lru_cache(maxsize=1)
def _feature_status() -> dict[str, str]:
    try:
        data = yaml.safe_load(FEATURES_FILE.read_text(encoding="utf-8")) or {}
    except OSError:
        return {}
    return {f["id"]: f.get("status", "EXPERIMENTAL") for f in data.get("features", []) if isinstance(f, dict)}


def status_for(metric: dict[str, Any]) -> str:
    feature = metric.get("feature")
    if not feature:
        return "NOT A DETECTION"
    return _feature_status().get(feature, "EXPERIMENTAL")


def catalogue() -> list[dict[str, Any]]:
    return [{**m, "accuracy_status": status_for(m)} for m in METRICS]


def metric(event_type: str) -> Optional[dict[str, Any]]:
    return _BY_ID.get(event_type)


def field_ids(event_types: list[str]) -> set[str]:
    """Measured values a rule over these event types may put a threshold on."""
    metrics = METRICS if "*" in event_types else [m for m in METRICS if m["id"] in event_types]
    return {f["id"] for m in metrics for f in m["fields"]}


def label(event_type: str) -> str:
    m = _BY_ID.get(event_type)
    return m["label"] if m else event_type.replace("_", " ").capitalize()
