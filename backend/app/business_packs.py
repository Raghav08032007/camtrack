"""Phase 8: business packs. What to set up for a kind of business, built only from what CamTrack measures.

Every rule in a pack uses an event type from backend/app/metric_catalogue.py, so its accuracy status comes from
features.yaml. Things a camera cannot measure (sales, theft, hygiene, PPE, productivity, who someone is) are not in
any pack; each pack says so in 'not_included'. Applying a pack needs the owner or a manager, creates its rules
through the same validation as the Rules page, records every rule as an undoable change (source 'pack'), and skips
rules that duplicate one the shop already has or need opening hours that are not set.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Optional

from backend.app import alerts as alert_engine
from backend.app import metric_catalogue, rule_changes
from backend.app.extensions import db
from backend.app.models import AlertRule, AuditLog, Camera, Organization, Zone

CAMERA_HEALTH = ["camera_health", "camera_dark_blocked", "camera_blurred", "camera_moved"]

_HEALTH_RULE = {"key": "camera_problems", "name": "Camera picture problems", "event_types": CAMERA_HEALTH,
                "schedule": "any", "min_severity": "low", "cooldown_seconds": 3600,
                "why": "Tells you when a camera turns dark, blurred, blocked or moved, so a camera never stops "
                       "watching without you knowing."}

PLACEMENT_COMMON = [
    "Mount cameras 2.5–3 m high, angled down about 30°, not straight down: the detector needs to see people's "
    "whole body from the side.",
    "Don't point a camera at a bright door, window or glass front; the people in front of it turn into dark shapes.",
    "Check every camera at night: the picture must stay clear with the camera's infrared (IR) on.",
]

PACKS: dict[str, dict[str, Any]] = {
    "retail": {
        "name": "Shop / supermarket / pharmacy",
        "zones": [
            {"type": "line", "name": "Door line", "view": "entrance",
             "why": "Counts people coming in and going out, for busiest hours and daily footfall."},
            {"type": "counter", "name": "Billing counter", "view": "billing_counter",
             "why": "Notices when nobody is at the counter."},
            {"type": "queue", "name": "Billing queue", "view": "billing_counter",
             "why": "Measures the queue at billing."},
            {"type": "intrusion", "name": "Store room", "view": "store_room",
             "why": "Watches the store room or cash area after closing."},
        ],
        "rules": [
            {"key": "counter_empty", "name": "Billing counter empty 5 min (opening hours)",
             "event_types": ["counter_unstaffed"], "field": "unstaffed_seconds", "field_min": 300,
             "schedule": "opening", "min_severity": "low", "cooldown_seconds": 900,
             "why": "Customers waiting at an empty counter is the most common complaint."},
            {"key": "long_queue", "name": "Long billing queue, 4+ people (opening hours)",
             "event_types": ["queue_surge"], "field": "queue_length", "field_min": 4, "schedule": "opening",
             "min_severity": "low", "cooldown_seconds": 600,
             "why": "Tells you when to open a second counter."},
            {"key": "after_closing", "name": "Someone inside after closing", "event_types": ["intrusion"],
             "schedule": "closed", "min_severity": "low", "cooldown_seconds": 300, "send_in_quiet_hours": True,
             "why": "Movement in a watched area when the shop is shut."},
            _HEALTH_RULE,
        ],
        "watch": ["line_cross", "queue_surge", "queue_walkaway", "counter_unstaffed"],
        "placement": ["Entrance camera: across the door so people cross the counting line sideways, not head-on.",
                      "Billing camera: one view that shows the counter and the whole queue."],
        "checklist": ["Morning: Today page shows every camera working.",
                      "Every week: mark new alerts correct or false alarm (this is how accuracy is measured).",
                      "Every week: look at Reports → busiest hours and plan counter staff for them."],
        "privacy": [],
        "not_included": ["Sales, bills or conversion (CamTrack has no sales data)",
                         "Theft or shoplifting detection", "Recognising faces or people"],
    },
    "restaurant": {
        "name": "Restaurant / café / cloud kitchen",
        "zones": [
            {"type": "line", "name": "Door line", "view": "entrance",
             "why": "Counts guests coming in, for busy hours by day."},
            {"type": "queue", "name": "Takeaway / billing queue", "view": "billing_counter",
             "why": "Measures the queue at takeaway or billing."},
            {"type": "counter", "name": "Cash counter", "view": "billing_counter",
             "why": "Notices when the cash counter is left empty."},
            {"type": "intrusion", "name": "Kitchen / store", "view": "kitchen",
             "why": "Watches the kitchen or store after closing."},
        ],
        "rules": [
            {"key": "long_queue", "name": "Long takeaway queue, 4+ people (opening hours)",
             "event_types": ["queue_surge"], "field": "queue_length", "field_min": 4, "schedule": "opening",
             "min_severity": "low", "cooldown_seconds": 600, "why": "Rush at the counter: add a hand."},
            {"key": "counter_empty", "name": "Cash counter empty 5 min (opening hours)",
             "event_types": ["counter_unstaffed"], "field": "unstaffed_seconds", "field_min": 300,
             "schedule": "opening", "min_severity": "low", "cooldown_seconds": 900,
             "why": "Nobody at the cash counter while open."},
            {"key": "after_closing", "name": "Someone in the kitchen or store after closing",
             "event_types": ["intrusion"], "schedule": "closed", "min_severity": "low", "cooldown_seconds": 300,
             "send_in_quiet_hours": True, "why": "Movement when the restaurant is shut."},
            _HEALTH_RULE,
        ],
        "watch": ["line_cross", "queue_surge", "queue_walkaway"],
        "placement": ["Entrance camera: across the door, not facing the street (passers-by are not guests).",
                      "Kitchen camera: only if staff agree; it watches the area, never who is working."],
        "checklist": ["Before opening: Today page shows every camera working.",
                      "Every week: compare busy hours by day in Reports with your staff rota."],
        "privacy": [],
        "not_included": ["Hygiene, uniform or food-safety checks", "Table turnaround or order times",
                         "Sales or bills", "Recognising faces or people"],
    },
    "clinic": {
        "name": "Clinic / diagnostic centre",
        "zones": [
            {"type": "dwell", "name": "Waiting area", "view": "waiting_area",
             "why": "Measures how long people wait in the waiting area."},
            {"type": "counter", "name": "Reception desk", "view": "billing_counter",
             "why": "Notices when reception is left empty."},
            {"type": "intrusion", "name": "Pharmacy / records store", "view": "store_room",
             "why": "Watches the pharmacy or records room after closing."},
        ],
        "rules": [
            {"key": "reception_empty", "name": "Reception empty 5 min (opening hours)",
             "event_types": ["counter_unstaffed"], "field": "unstaffed_seconds", "field_min": 300,
             "schedule": "opening", "min_severity": "low", "cooldown_seconds": 900,
             "why": "Patients arriving to an empty desk."},
            {"key": "long_wait", "name": "Someone waiting 20+ min (opening hours)", "event_types": ["loitering"],
             "field": "dwell_seconds", "field_min": 1200, "schedule": "opening", "min_severity": "low",
             "cooldown_seconds": 900, "why": "Long waits in the waiting area."},
            {"key": "after_closing", "name": "Someone in the pharmacy after closing", "event_types": ["intrusion"],
             "schedule": "closed", "min_severity": "low", "cooldown_seconds": 300, "send_in_quiet_hours": True,
             "why": "Movement in the pharmacy or records room when closed."},
            _HEALTH_RULE,
        ],
        "watch": ["loitering", "counter_unstaffed"],
        "placement": ["Never put a camera in consultation rooms, examination areas or toilets.",
                      "Waiting-area camera: show the seats, not the doctor's door."],
        "checklist": ["Morning: Today page shows every camera working.",
                      "Keep 'Blur faces' on in Settings."],
        "privacy": ["Turn on face blur for snapshots, clips and live view (Settings).",
                    "CamTrack never identifies patients; alerts describe an area, not a person."],
        "not_included": ["Identifying patients or staff", "Medical events (falls are only an experimental hint)",
                         "Appointment or billing data"],
    },
    "warehouse": {
        "name": "Warehouse / godown / logistics",
        "zones": [
            {"type": "gate", "name": "Main gate", "view": "gate",
             "why": "Counts vehicles at the gate and how long they wait."},
            {"type": "intrusion", "name": "Dock / godown", "view": "loading_dock",
             "why": "Watches the dock or godown after closing."},
        ],
        "rules": [
            {"key": "vehicle_wait", "name": "Vehicle waiting at the gate 15+ min", "event_types": ["vehicle_gate_dwell"],
             "field": "dwell_seconds", "field_min": 900, "schedule": "any", "min_severity": "low",
             "cooldown_seconds": 900, "why": "Trucks waiting too long at the gate."},
            {"key": "after_closing", "name": "Movement at the dock or gate after closing",
             "event_types": ["intrusion", "vehicle_gate_entry"], "schedule": "closed", "min_severity": "low",
             "cooldown_seconds": 300, "send_in_quiet_hours": True,
             "why": "People or vehicles when the godown is shut."},
            _HEALTH_RULE,
        ],
        "watch": ["vehicle_gate_entry", "vehicle_gate_dwell"],
        "placement": ["Gate camera: side-on to the gate so a vehicle stays in view while it waits.",
                      "Outdoor cameras: check they are tight on their mounts (wind moves them)."],
        "checklist": ["Morning: Today page shows every camera working.",
                      "Every week: Reports → vehicles by hour, to plan the dock team."],
        "privacy": [],
        "not_included": ["Reading number plates (Labs only, not measured)", "Identifying drivers",
                         "Stock or dispatch counts"],
    },
    "factory": {
        "name": "Factory / workshop",
        "zones": [
            {"type": "intrusion", "name": "Restricted bay", "view": "restricted_area",
             "why": "Watches a dangerous or restricted area (high voltage, press, store)."},
            {"type": "line", "name": "Entrance line", "view": "entrance",
             "why": "Counts people in and out at shift change."},
        ],
        "rules": [
            {"key": "restricted_bay", "name": "Someone in the restricted bay", "event_types": ["intrusion"],
             "schedule": "any", "min_severity": "low", "cooldown_seconds": 300,
             "why": "Anyone entering a restricted area, at any time."},
            {"key": "after_closing", "name": "Movement after closing", "event_types": ["intrusion", "line_cross"],
             "schedule": "closed", "min_severity": "low", "cooldown_seconds": 300, "send_in_quiet_hours": True,
             "why": "People on site when the factory is shut."},
            _HEALTH_RULE,
        ],
        "watch": ["intrusion", "line_cross"],
        "placement": ["Restricted-bay camera: the whole bay boundary in view, so the zone can follow it.",
                      "Dusty areas: clean lenses weekly; a blurred picture misses people."],
        "checklist": ["Start of shift: Today page shows every camera working.",
                      "Fire and fall alerts are experimental colour/shape checks: never rely on them for safety."],
        "privacy": [],
        "not_included": ["PPE, helmet or vest checks", "Worker productivity or idle machines",
                         "Certified fire or smoke detection"],
    },
}

ALIASES = {"supermarket": "retail", "pharmacy": "retail", "jewellery": "retail", "shop": "retail",
           "cafe": "restaurant", "hospital": "clinic", "godown": "warehouse", "logistics": "warehouse",
           "industrial": "factory", "workshop": "factory"}


def pack_key(business_type: Optional[str]) -> Optional[str]:
    key = (business_type or "").strip().lower()
    key = ALIASES.get(key, key)
    return key if key in PACKS else None


def _with_status(metric_id: str) -> dict[str, Any]:
    m = metric_catalogue.metric(metric_id) or {"id": metric_id, "label": metric_id}
    return {"id": metric_id, "label": m["label"], "accuracy_status": metric_catalogue.status_for(m)}


def rule_fields(item: dict[str, Any], org: Optional[Organization]) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    """The AlertRule fields for one pack rule in this shop, or (None, why it can't be added yet)."""
    from backend.app.assistant.rule_draft import _schedule

    sched, missing = _schedule({"kind": item["schedule"]}, org, [])
    if missing:
        return None, "Set your opening hours in Settings first."
    data = {"name": item["name"], "event_types": item["event_types"], "schedule": sched or {},
            "min_severity": item.get("min_severity", "low"), "cooldown_seconds": item.get("cooldown_seconds", 300),
            "send_in_quiet_hours": bool(item.get("send_in_quiet_hours")), "enabled": True}
    if item.get("field"):
        data.update(field=item["field"], field_min=item["field_min"])
    return data, None


def _duplicate(data: dict[str, Any], rules: list[AlertRule]) -> Optional[AlertRule]:
    for r in rules:
        if r.is_default:
            continue
        if r.name.strip().lower() == data["name"].strip().lower():
            return r
        if (sorted(r.event_types or []) == sorted(data["event_types"]) and (r.schedule_json or {}) == data["schedule"]
                and r.field == data.get("field") and r.field_min == data.get("field_min")
                and sorted(r.camera_ids or []) == sorted(data.get("camera_ids", []))
                and sorted(r.zone_ids or []) == sorted(data.get("zone_ids", []))):
            return r
    return None


def preview(org_id: int, key: str) -> dict[str, Any]:
    """What applying the pack would do in this shop: rules to add or skip, zones still to draw, and the rest."""
    pack = PACKS[key]
    org = db.session.get(Organization, org_id)
    rules = AlertRule.query.filter_by(organization_id=org_id).all()
    zones = Zone.query.filter_by(organization_id=org_id).order_by(Zone.id).all()
    cameras = Camera.query.filter_by(organization_id=org_id).order_by(Camera.id).all()
    # A zone of the right type elsewhere in the shop is not enough. Match an explicitly
    # declared camera view (or the exact template zone name if the view is unknown).
    views = ((org.business_profile or {}).get("camera_views") or {}) if org else {}
    cam_names = {c.id: c.name for c in cameras}
    unique_names = {name for name in cam_names.values() if list(cam_names.values()).count(name) == 1}
    out_zones = []
    for template in pack["zones"]:
        matches = [z for z in zones if z.type == template["type"] and cam_names.get(z.camera_id) in unique_names and
                   (views.get(cam_names.get(z.camera_id)) == template["view"] or
                    (not views.get(cam_names.get(z.camera_id)) and z.name.casefold() == template["name"].casefold()))]
        out_zones.append({**template, "drawn": bool(matches), "zone_ids": [z.id for z in matches]})
    from backend.app.assistant.rule_draft import ZONE_TYPES
    out_rules = []
    for item in pack["rules"]:
        data, why_not = rule_fields(item, org)
        scope = set()
        if data and not cameras:
            why_not = "Add a camera first."
        if data and not why_not:
            for kind in item["event_types"]:
                needed = ZONE_TYPES.get(kind, ())
                if not needed:
                    continue
                matching = {zid for z in out_zones if z["type"] in needed for zid in z["zone_ids"]}
                if not matching:
                    why_not = "Draw and label the matching zone on its camera first."
                    break
                scope.update(matching)
            if scope:
                data["zone_ids"] = sorted(scope)
        dup = _duplicate(data, rules) if data and not why_not else None
        out_rules.append({"key": item["key"], "name": item["name"], "why": item["why"],
                          "metrics": [_with_status(t) for t in item["event_types"]],
                          "zone_ids": sorted(scope),
                          "schedule": data.get("schedule", {}) if data else {},
                          "scope": [f"{cam_names.get(z.camera_id, '')}: {z.name}" for z in zones if z.id in scope],
                          "status": "skip" if why_not or dup else "add",
                          "reason": why_not or (f'You already have "{dup.name}".' if dup else None)})
    fingerprint = hashlib.sha256(json.dumps({"org": org_id, "key": key, "rules": out_rules},
                                             sort_keys=True, ensure_ascii=True).encode()).hexdigest()
    return {"preview_token": fingerprint, "key": key, "name": pack["name"], "rules": out_rules, "zones": out_zones,
            "watch": [_with_status(m) for m in pack["watch"]], "placement": pack["placement"] + PLACEMENT_COMMON,
            "checklist": pack["checklist"], "privacy": pack["privacy"], "not_included": pack["not_included"],
            "cameras": len(cameras), "privacy_blur_on": bool(org.privacy_blur_default) if org else True}


def apply(org_id: int, user_id: Optional[int], key: str, preview_token: str) -> dict[str, Any]:
    """Add the pack's rules (the 'add' ones from preview), set the business type, and record undoable changes."""
    # Serialize pack applications for this organisation on databases supporting row locks.
    org = Organization.query.filter_by(id=org_id).with_for_update().one_or_none()
    if org is None:
        raise ValueError("Business not found.")
    pv = preview(org_id, key)
    if preview_token != pv["preview_token"]:
        raise ValueError("The pack preview changed. Review the current preview before applying.")
    by_key = {i["key"]: i for i in PACKS[key]["rules"]}
    if not any(row["status"] == "add" for row in pv["rules"]):
        raise ValueError("No rules are ready to add. Review the skipped items in the preview.")
    alert_engine.ensure_default_rule(org_id)
    created, change_ids = [], []
    for row in pv["rules"]:
        if row["status"] != "add":
            continue
        data, _ = rule_fields(by_key[row["key"]], org)
        data["zone_ids"] = row["zone_ids"]
        rule = AlertRule(organization_id=org_id, name=data["name"], event_types=data["event_types"])
        err = rule_changes._apply(rule, data, org_id)
        if err:  # a pack rule that fails validation is a bug in the pack; never half-apply silently
            db.session.rollback()
            raise ValueError(f"{row['name']}: {err}")
        db.session.add(rule)
        db.session.flush()
        change_ids.append(rule_changes.record(org_id, user_id, "create", rule, None, source="pack",
                                              request_text=f"pack:{key}").id)
        created.append(rule.to_dict())
    if org is not None:
        org.business_type = key
    db.session.add(AuditLog(organization_id=org_id, user_id=user_id, action="APPLY_BUSINESS_PACK",
                            detail=f"pack {key}: {len(created)} rules added, changes {change_ids}"[:255]))
    db.session.commit()
    return {"key": key, "created": created, "change_ids": change_ids,
            "skipped": [r for r in pv["rules"] if r["status"] != "add"],
            "zones_to_draw": [z for z in pv["zones"] if not z["drawn"]]}


def applied(org_id: int, key: str) -> bool:
    from backend.app.models import RuleChange

    return RuleChange.query.filter_by(organization_id=org_id, source="pack", request_text=f"pack:{key}",
                                      undone_by=None).first() is not None
