"""Vehicle intelligence: gate visits, the owner's vehicle lists, and plate text handling.

Plates are personal data. Plate reading is off unless the owner turns it on; while it is off, any plate text an edge
agent sends is dropped before the event is stored. CamTrack does not include a plate reader (OCR model) yet: the
edge reports a plate only if one is installed and validated. Vehicle counts, times and dwell work without it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from backend.app.extensions import db
from backend.app.models import Camera, Event, Organization, VehicleListEntry
from edge_core.plates import best_match, check_format, normalise, repair

VEHICLE_TYPES = ("vehicle_gate_entry", "vehicle_gate_dwell")
PLATE_KEYS = ("plate", "plate_text", "plate_raw", "plate_confidence", "plate_crop")
WATCH_EVENT = "vehicle_watchlist_match"
MIN_PLATE_CONFIDENCE = 0.0  # the reader's own threshold applies on the edge; the server keeps what it was sent


def annotate(org: Organization, kind: str, meta: dict[str, Any]) -> tuple[dict[str, Any], Optional[VehicleListEntry]]:
    """Tidy plate text on a vehicle event. Returns (meta, watch-list entry it matched or None)."""
    raw = meta.get("plate_text") or meta.get("plate")
    if kind not in VEHICLE_TYPES or not raw:
        return meta, None
    if not org.plate_reading_enabled:
        clean = {k: v for k, v in meta.items() if k not in PLATE_KEYS}
        clean["plate_dropped"] = "plate reading is off for this shop"
        return clean, None
    fixed = repair(raw)
    out = {**meta, "plate_raw": normalise(raw), "plate_norm": fixed["plate"], "plate_display": fixed["display"],
           "plate_valid": fixed["valid"], "plate_repaired": fixed["repaired"]}
    out.pop("plate", None)
    out.pop("plate_text", None)
    entries = VehicleListEntry.query.filter_by(organization_id=org.id).all()
    hit = best_match(fixed["plate"], [(e.id, e.plate) for e in entries], max_cost=0.5)
    if not hit:
        return out, None
    entry = next(e for e in entries if e.id == hit["key"])
    out["vehicle_list"] = {"entry_id": entry.id, "list_type": entry.list_type, "label": entry.label or "",
                           "exact": hit["exact"], "cost": hit["cost"]}
    return out, entry if entry.list_type == "watch" else None


def watch_event(source: Event, entry: VehicleListEntry) -> Event:
    """A separate high-severity event, so the owner's alert rules (not this code) decide who hears about it."""
    meta = source.meta_json or {}
    return Event(organization_id=source.organization_id, camera_id=source.camera_id, type=WATCH_EVENT,
                 severity="high", occurred_at=source.occurred_at, snapshot_path=source.snapshot_path,
                 clip_path=source.clip_path,
                 meta_json={"source_event_id": source.id, "plate_norm": meta.get("plate_norm"),
                            "plate_display": meta.get("plate_display"), "label": meta.get("label"),
                            "watch_entry_id": entry.id, "watch_label": entry.label or "",
                            "exact": meta.get("vehicle_list", {}).get("exact"),
                            "note": "Plate reads can be wrong. Check the photo before acting."})


def visits(org_id: int, start: datetime, end: datetime, camera_ids: Optional[list[int]] = None,
           merge_s: float = 60.0) -> dict[str, Any]:
    """Vehicle visits at gate zones in [start, end): entries on one camera within merge_s are one visit."""
    q = Event.query.filter(Event.organization_id == org_id, Event.type.in_(VEHICLE_TYPES),
                           Event.occurred_at >= start, Event.occurred_at < end)
    if camera_ids:
        q = q.filter(Event.camera_id.in_(camera_ids))
    evs = q.order_by(Event.camera_id, Event.occurred_at).limit(20000).all()
    names = {c.id: c.name for c in Camera.query.filter_by(organization_id=org_id).all()}
    out: list[dict[str, Any]] = []
    open_by_track: dict[tuple[int, Any], dict[str, Any]] = {}
    for e in evs:
        meta = e.meta_json or {}
        if e.type == "vehicle_gate_dwell":
            v = open_by_track.get((e.camera_id, meta.get("track_id")))
            if v is not None and isinstance(meta.get("dwell_seconds"), (int, float)):
                v["dwell_seconds"] = max(v["dwell_seconds"] or 0, float(meta["dwell_seconds"]))
            continue
        last = out[-1] if out else None
        plate = meta.get("plate_norm")
        if last and last["camera_id"] == e.camera_id and \
                (e.occurred_at - last["_last"]).total_seconds() <= merge_s and \
                not (plate and last["plate"] and plate != last["plate"]):
            last["_last"] = e.occurred_at
            last["sightings"] += 1
            last["plate"] = last["plate"] or plate
            open_by_track[(e.camera_id, meta.get("track_id"))] = last
            continue
        v = {"event_id": e.id, "camera_id": e.camera_id, "camera": names.get(e.camera_id), "first_seen":
             e.occurred_at.isoformat() + "Z", "_last": e.occurred_at, "kind": meta.get("label"), "sightings": 1,
             "plate": plate, "plate_display": meta.get("plate_display"), "plate_valid": meta.get("plate_valid"),
             "list": meta.get("vehicle_list"), "dwell_seconds": None, "has_photo": bool(e.snapshot_path)}
        out.append(v)
        open_by_track[(e.camera_id, meta.get("track_id"))] = v
    for v in out:
        v.pop("_last", None)
    out.sort(key=lambda v: v["first_seen"], reverse=True)
    with_plate = [v for v in out if v["plate"]]
    by_list: dict[str, int] = {"known": 0, "watch": 0}
    for v in with_plate:
        if v["list"]:
            by_list[v["list"]["list_type"]] = by_list.get(v["list"]["list_type"], 0) + 1
    kinds: dict[str, int] = {}
    for v in out:
        kinds[v["kind"] or "unknown"] = kinds.get(v["kind"] or "unknown", 0) + 1
    return {"visits": out, "total": len(out), "by_kind": kinds, "plates_read": len(with_plate),
            "not_read": len(out) - len(with_plate), "known": by_list["known"], "watch": by_list["watch"],
            "unknown_plates": len(with_plate) - by_list["known"] - by_list["watch"]}


def add_entry(org_id: int, user_id: Optional[int], plate: str, list_type: str, label: str = "",
              note: str = "") -> tuple[Optional[VehicleListEntry], Optional[str]]:
    fmt = check_format(plate)
    if not fmt["plate"] or len(fmt["plate"]) < 4:
        return None, "Type the plate number, for example TN 09 AB 1234."
    if list_type not in ("known", "watch"):
        return None, "list_type must be known or watch"
    if VehicleListEntry.query.filter_by(organization_id=org_id, plate=fmt["plate"]).first():
        return None, f"{fmt['display']} is already on a list."
    entry = VehicleListEntry(organization_id=org_id, plate=fmt["plate"], list_type=list_type,
                             label=(label or "").strip()[:80] or None, note=(note or "").strip()[:160] or None,
                             created_by_user_id=user_id)
    db.session.add(entry)
    return entry, None
