"""Phase 10 API: plain-language search (/api/search) and vehicles (/api/vehicles).

Search is open to every signed-in role, like the events list. Plate numbers are personal data: only the owner and
managers see them, search by them, manage the vehicle lists or switch plate reading on.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required

from backend.app import picture_search, smart_search, vehicles
from backend.app.validation import id_arg, int_arg
from backend.app.extensions import db
from backend.app.models import AuditLog, Event, Organization, SearchFeedback, VehicleListEntry

search_bp = Blueprint("smart_search", __name__, url_prefix="/api/search")
vehicles_bp = Blueprint("vehicles", __name__, url_prefix="/api/vehicles")

PLATE_META = ("plate_norm", "plate_display", "plate_raw", "plate_valid", "plate_repaired", "vehicle_list",
              "plate", "plate_text", "watch_label")


def _org_id() -> int:
    return int(get_jwt()["org_id"])


def _user_id() -> Optional[int]:
    try:
        return int(get_jwt_identity())
    except (TypeError, ValueError):
        return None


def can_see_plates() -> bool:
    return str(get_jwt().get("role") or "") in ("owner", "manager")


def redact_plates(evt: dict[str, Any]) -> dict[str, Any]:
    """Remove plate details from an event dict for roles that may not see them."""
    meta = {k: v for k, v in (evt.get("meta_json") or {}).items() if k not in PLATE_META}
    return {**evt, "meta_json": meta, "plate": None}


def _norm_query(q: str) -> str:
    return re.sub(r"\s+", " ", (q or "").strip().lower())[:200]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# -- search ------------------------------------------------------------------------------------------------------
@search_bp.get("")
@jwt_required()
def search():
    q = str(request.args.get("q") or "").strip()
    if not q:
        return jsonify({"error": "Type what you are looking for, e.g. trucks at the gate yesterday evening"}), 400
    if len(q) > 200:
        return jsonify({"error": "Keep the search under 200 characters"}), 400
    try:
        limit = int_arg("limit", 50, 1, 200)
    except ValueError:
        return jsonify({"error": "limit must be a number"}), 400
    org_id = _org_id()
    result = run_search(org_id, q, limit)
    marks = {f.event_id: f.relevant for f in SearchFeedback.query.filter_by(organization_id=org_id,
                                                                            query_text=_norm_query(q)).all()}
    for e in result["events"]:
        e["search_mark"] = marks.get(e["id"])
    return jsonify(result)


def run_search(org_id: int, q: str, limit: int = 50) -> dict[str, Any]:
    """The search, with plate details removed for roles that may not see them."""
    from backend.app.branches import camera_ids

    plates_ok = can_see_plates()
    result = smart_search.run(q, org_id, limit=limit, camera_scope=camera_ids(org_id))
    if not plates_ok:
        if "plate" in result["filters"] or "plate_suffix" in result["filters"]:
            return {**result, "events": [], "total": 0,
                    "note": "Searching by number plate is for the owner or a manager."}
        result["events"] = [redact_plates(e) for e in result["events"]]
    return result


@search_bp.get("/pictures")
@jwt_required()
def search_pictures():
    """Alert photos that show, or have written in them, what the question says. For the owner and managers (roles.py)."""
    from backend.app.branches import camera_ids

    q = str(request.args.get("q") or "").strip()
    if not q or len(q) > 200:
        return jsonify({"error": "Type what to look for in the photos, up to 200 characters"}), 400
    org_id = _org_id()
    result = picture_search.search(q, org_id, camera_scope=camera_ids(org_id))
    marks = {f.event_id: f.relevant for f in SearchFeedback.query.filter_by(organization_id=org_id,
                                                                            query_text=_norm_query(q)).all()}
    for e in result["events"]:
        e["search_mark"] = marks.get(e["id"])
    return jsonify(result)


@search_bp.get("/pictures/status")
@jwt_required()
def picture_status():
    from backend.app.branches import camera_ids

    org_id = _org_id()
    return jsonify(picture_search.status(org_id, camera_ids(org_id)))


@search_bp.put("/pictures/settings")
@jwt_required()
def picture_settings():
    """Turn searching in photos on or off (owner only, roles.py). Off deletes everything worked out from the photos."""
    enabled = (request.get_json(silent=True) or {}).get("enabled")
    if not isinstance(enabled, bool):
        return jsonify({"error": "enabled must be true or false"}), 400
    org_id = _org_id()
    if enabled and not picture_search.installed():
        return jsonify({"error": "Searching in photos is not installed on this CamTrack server.",
                        "reason_code": "PICTURES_NOT_INSTALLED"}), 409
    picture_search.switch(org_id, enabled)
    db.session.add(AuditLog(organization_id=org_id, user_id=_user_id(), action="PICTURE_SEARCH_SET",
                            detail="on" if enabled else "off"))
    db.session.commit()
    return jsonify(picture_search.status(org_id))


@search_bp.post("/feedback")
@jwt_required()
def search_feedback():
    """Mark one result: was this the kind of event the question asked for? These marks measure search precision."""
    payload = request.get_json(silent=True) or {}
    org_id = _org_id()
    q = _norm_query(str(payload.get("query") or ""))
    if not q:
        return jsonify({"error": "query is required"}), 400
    try:
        event_id = int(payload.get("event_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "event_id must be a number"}), 400
    from backend.app.branches import camera_visible

    evt = Event.query.filter_by(id=event_id, organization_id=org_id).first()
    if not evt or not camera_visible(evt.camera):
        return jsonify({"error": "Event not found"}), 404
    relevant = payload.get("relevant")
    row = SearchFeedback.query.filter_by(organization_id=org_id, query_text=q, event_id=event_id).first()
    if relevant is None:  # undo
        if row:
            db.session.delete(row)
        db.session.commit()
        return jsonify({"ok": True, "mark": None})
    if not isinstance(relevant, bool):
        return jsonify({"error": "relevant must be true, false or null"}), 400
    if row:
        row.relevant, row.user_id = relevant, _user_id()
    else:
        db.session.add(SearchFeedback(organization_id=org_id, user_id=_user_id(), query_text=q, event_id=event_id,
                                      relevant=relevant))
    db.session.commit()
    return jsonify({"ok": True, "mark": relevant})


@search_bp.get("/precision")
@jwt_required()
def search_precision():
    """Share of marked results that were right, from the shop's own marks only."""
    rows = SearchFeedback.query.filter_by(organization_id=_org_id()).all()
    right = sum(1 for r in rows if r.relevant)
    queries = {r.query_text for r in rows}
    return jsonify({"marked": len(rows), "right": right, "wrong": len(rows) - right, "queries": len(queries),
                    "precision": round(right / len(rows), 4) if rows else None,
                    "note": "From your own marks on search results. Results you did not mark are not counted."})


# -- vehicles ----------------------------------------------------------------------------------------------------
def _forbidden():
    return jsonify({"error": "Only the owner or a manager can see vehicles and number plates"}), 403


def _parse_iso(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


@vehicles_bp.get("")
@jwt_required()
def vehicle_overview():
    if not can_see_plates():
        return _forbidden()
    org_id = _org_id()
    org = db.session.get(Organization, org_id)
    end = _parse_iso(request.args.get("end")) or _utcnow()
    start = _parse_iso(request.args.get("start")) or end - timedelta(days=1)
    if (request.args.get("start") and _parse_iso(request.args.get("start")) is None) or \
            (request.args.get("end") and _parse_iso(request.args.get("end")) is None):
        return jsonify({"error": "start and end must be ISO times with a zone"}), 400
    if end <= start or end - start > timedelta(days=31):
        return jsonify({"error": "Choose a range of up to 31 days, end after start"}), 400
    cam = id_arg("camera_id")
    data = vehicles.visits(org_id, start, end, [cam] if cam else None)
    return jsonify({**data, "start": start.isoformat() + "Z", "end": end.isoformat() + "Z",
                    "plate_reading_enabled": bool(org.plate_reading_enabled),
                    "plate_reader_installed": False,
                    "reader_note": "CamTrack does not include a plate reader yet, so plates are not read. Vehicle "
                                   "counts, times and waiting time at the gate still work."})


@vehicles_bp.get("/lists")
@jwt_required()
def list_entries():
    if not can_see_plates():
        return _forbidden()
    rows = VehicleListEntry.query.filter_by(organization_id=_org_id()).order_by(VehicleListEntry.list_type,
                                                                              VehicleListEntry.plate).all()
    return jsonify({"entries": [{**r.to_dict(), "display": vehicles.check_format(r.plate)["display"]} for r in rows]})


@vehicles_bp.post("/lists")
@jwt_required()
def add_list_entry():
    if not can_see_plates():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    org_id = _org_id()
    entry, err = vehicles.add_entry(org_id, _user_id(), str(payload.get("plate") or ""),
                                    str(payload.get("list_type") or "known"), str(payload.get("label") or ""),
                                    str(payload.get("note") or ""))
    if err:
        return jsonify({"error": err}), 409 if "already" in err else 400
    db.session.add(AuditLog(organization_id=org_id, user_id=_user_id(), action="VEHICLE_LIST_ADD",
                            detail=f"{entry.list_type}: {entry.plate}"))
    db.session.commit()
    return jsonify({"entry": entry.to_dict()}), 201


@vehicles_bp.delete("/lists/<int:entry_id>")
@jwt_required()
def remove_list_entry(entry_id: int):
    if not can_see_plates():
        return _forbidden()
    org_id = _org_id()
    entry = VehicleListEntry.query.filter_by(id=entry_id, organization_id=org_id).first()
    if not entry:
        return jsonify({"error": "Not found"}), 404
    db.session.add(AuditLog(organization_id=org_id, user_id=_user_id(), action="VEHICLE_LIST_REMOVE",
                            detail=f"{entry.list_type}: {entry.plate}"))
    db.session.delete(entry)
    db.session.commit()
    return jsonify({"ok": True})


@vehicles_bp.put("/settings")
@jwt_required()
def vehicle_settings():
    """Turn plate reading on or off. Only the owner: it decides whether personal data is kept."""
    if str(get_jwt().get("role") or "") != "owner":
        return jsonify({"error": "Only the owner can turn plate reading on or off"}), 403
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload.get("plate_reading_enabled"), bool):
        return jsonify({"error": "plate_reading_enabled must be true or false"}), 400
    org_id = _org_id()
    org = db.session.get(Organization, org_id)
    org.plate_reading_enabled = payload["plate_reading_enabled"]
    if not org.plate_reading_enabled:
        picture_search.forget_plates(org_id)
    db.session.add(AuditLog(organization_id=org_id, user_id=_user_id(), action="PLATE_READING_SET",
                            detail="on" if org.plate_reading_enabled else "off"))
    db.session.commit()
    return jsonify({"plate_reading_enabled": org.plate_reading_enabled})
