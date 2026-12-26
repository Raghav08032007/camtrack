"""Phase 3: event search (time, camera, type, severity, rating) and the per-camera timeline.

All times in requests are ISO 8601 with a time zone; stored times are naive UTC. Results are pages of at
most 500, newest first, with a cursor for the next page and the total number of matches.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Optional

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required
from sqlalchemy import and_, func, or_

from backend.app.accuracy_routes import status_segments
from backend.app.edge_routes import camera_agent
from backend.app.validation import parse_id
from backend.app.extensions import db
from backend.app.models import Camera, CameraStatusChange, EdgeAgent, Event

events_bp = Blueprint("event_timeline", __name__, url_prefix="/api/events")

MAX_PAGE = 500
MAX_TIMELINE_DAYS = 7
MAX_TIMELINE_EVENTS = 5000

# What an owner reads for each event type (dashboard filters and timeline labels).
EVENT_LABELS: dict[str, str] = {
    "intrusion": "Someone in a watched area",
    "after_hours": "Movement after hours",
    "line_cross": "Crossed a counting line",
    "loitering": "Someone waiting too long",
    "queue_surge": "Long queue",
    "queue_walkaway": "Customer left the queue",
    "counter_unstaffed": "Counter left unstaffed",
    "vehicle_gate_entry": "Vehicle at the gate",
    "vehicle_gate_dwell": "Vehicle waiting at the gate",
    "vehicle_watchlist_match": "Watch-list vehicle at the gate",
    "camera_health": "Camera picture problem",
    "camera_dark_blocked": "Camera dark or blocked",
    "camera_blurred": "Camera picture blurred",
    "camera_moved": "Camera was moved",
    "test_alert": "Test alert",
    "ops_watch_alert": "Service watch alert",
    "fire_smoke_experimental": "Possible smoke or fire (experimental)",
    "fall_assistive_experimental": "Possible fall (experimental)",
    "spill_experimental": "Possible spill (experimental)",
    "ppe_violation_experimental": "Missing safety gear (experimental)",
}
SEVERITIES = ("low", "medium", "high", "critical")


def label_for(kind: str) -> str:
    return EVENT_LABELS.get(kind) or kind.replace("_", " ").capitalize()


def parse_aware(value: Optional[str], name: str) -> tuple[Optional[datetime], Optional[str]]:
    """ISO time with a zone -> naive UTC. Times without a zone are refused (they are ambiguous)."""
    if not value:
        return None, None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None, f"{name} must be an ISO time with a time zone, e.g. 2026-12-24T09:00:00+05:30"
    if dt.tzinfo is None:
        return None, f"{name} needs a time zone (for example +05:30 or Z)"
    return dt.astimezone(timezone.utc).replace(tzinfo=None), None


def _legacy_day(value: Optional[str], offset_min: int, name: str) -> tuple[Optional[datetime], Optional[str]]:
    """Older dashboards send YYYY-MM-DD; read it as a local day using tz_offset_minutes (UTC if absent)."""
    if not value:
        return None, None
    try:
        day = datetime.strptime(str(value), "%Y-%m-%d")
    except ValueError:
        return None, f"{name} must be a date like 2026-12-24"
    return day - timedelta(minutes=offset_min), None


def filtered_events(org_id: int, args: Mapping[str, Any]):
    """Build the filtered query; returns (query, error)."""
    query = Event.query.filter(Event.organization_id == org_id)
    if args.get("camera_id"):
        try:
            query = query.filter(Event.camera_id == parse_id(args["camera_id"]))
        except (TypeError, ValueError):
            return None, "camera_id must be a number"
    kinds = [t for t in str(args.get("types") or args.get("type") or "").split(",") if t.strip()]
    if kinds:
        query = query.filter(Event.type.in_([k.strip()[:48] for k in kinds]))
    sevs = [v.strip().lower() for v in str(args.get("severity") or "").split(",") if v.strip()]
    if sevs:
        if any(v not in SEVERITIES for v in sevs):
            return None, f"severity must be one of {', '.join(SEVERITIES)}"
        query = query.filter(Event.severity.in_(sevs))
    fb = str(args.get("feedback") or "").strip().lower()
    if fb:
        if fb not in ("up", "down", "unrated"):
            return None, "feedback must be up, down or unrated"
        query = query.filter(Event.feedback.is_(None) if fb == "unrated" else Event.feedback == fb)

    start, err = parse_aware(args.get("start"), "start")
    if err:
        return None, err
    end, err = parse_aware(args.get("end"), "end")
    if err:
        return None, err
    try:
        offset = int(args.get("tz_offset_minutes") or 0)
    except (TypeError, ValueError):
        return None, "tz_offset_minutes must be a whole number of minutes"
    if not -840 <= offset <= 840:
        return None, "tz_offset_minutes must be between -840 and 840"
    if start is None:
        start, err = _legacy_day(args.get("start_date"), offset, "start_date")
        if err:
            return None, err
    if end is None:
        end, err = _legacy_day(args.get("end_date"), offset, "end_date")
        if err:
            return None, err
        if end is not None:
            end += timedelta(days=1)  # the whole end day
    if start is not None and end is not None and end <= start:
        return None, "end must be after start"
    if start is not None:
        query = query.filter(Event.occurred_at >= start)
    if end is not None:
        query = query.filter(Event.occurred_at < end)
    return query, None


def _cursor(evt: Event) -> str:
    return f"{evt.occurred_at.isoformat()}|{evt.id}"


def page_events(query, args: Mapping[str, Any]):
    """One page, newest first. Returns (body, error)."""
    try:
        limit = int(args.get("limit") or 100)
    except (TypeError, ValueError):
        return None, "limit must be a number"
    if not 1 <= limit <= MAX_PAGE:
        return None, f"limit must be between 1 and {MAX_PAGE}"
    total = query.order_by(None).count()
    before = args.get("before")
    if before:
        try:
            at_raw, id_raw = str(before).rsplit("|", 1)
            at, ident = datetime.fromisoformat(at_raw), int(id_raw)
        except ValueError:
            return None, "before must be the next_cursor of an earlier page"
        query = query.filter(or_(Event.occurred_at < at, and_(Event.occurred_at == at, Event.id < ident)))
    rows = query.order_by(Event.occurred_at.desc(), Event.id.desc()).limit(limit + 1).all()
    more = len(rows) > limit
    rows = rows[:limit]
    events = [{**e.to_dict(), "label": label_for(e.type)} for e in rows]
    return {"events": events, "total": total, "limit": limit,
            "next_cursor": _cursor(rows[-1]) if more and rows else None}, None


def _iso(dt: datetime) -> str:
    return dt.isoformat() + "Z"


@events_bp.get("/types")
@jwt_required()
def event_types():
    """Event types this organisation actually has, with counts, so a filter never offers an empty choice."""
    org_id = int(get_jwt()["org_id"])
    rows = (db.session.query(Event.type, func.count(Event.id)).filter(Event.organization_id == org_id)
            .group_by(Event.type).order_by(func.count(Event.id).desc()).all())
    return jsonify({"types": [{"type": t, "label": label_for(t), "count": int(n)} for t, n in rows]})


@events_bp.get("/timeline")
@jwt_required()
def timeline():
    """Per camera, for a window of up to 7 days: when it was online, its events, and recorded footage."""
    org_id = int(get_jwt()["org_id"])
    start, err = parse_aware(request.args.get("start"), "start")
    if err or start is None:
        return jsonify({"error": err or "start is required"}), 400
    end, err = parse_aware(request.args.get("end"), "end")
    if err or end is None:
        return jsonify({"error": err or "end is required"}), 400
    if end <= start or end - start > timedelta(days=MAX_TIMELINE_DAYS):
        return jsonify({"error": f"end must be after start, at most {MAX_TIMELINE_DAYS} days later"}), 400
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    status_end = min(end, now)  # no status is known for time that has not happened yet

    cams = Camera.query.filter_by(organization_id=org_id).order_by(Camera.id)
    if request.args.get("camera_id"):
        try:
            cams = cams.filter(Camera.id == parse_id(request.args["camera_id"]))
        except ValueError:
            return jsonify({"error": "camera_id must be a number"}), 400
    cams = cams.all()
    cam_ids = [c.id for c in cams]
    events = (Event.query.filter(Event.organization_id == org_id, Event.camera_id.in_(cam_ids or [-1]),
                                 Event.occurred_at >= start, Event.occurred_at < end)
              .order_by(Event.occurred_at).limit(MAX_TIMELINE_EVENTS + 1).all())
    truncated = len(events) > MAX_TIMELINE_EVENTS
    events = events[:MAX_TIMELINE_EVENTS]
    changes = (CameraStatusChange.query.filter(CameraStatusChange.organization_id == org_id,
                                               CameraStatusChange.camera_id.in_(cam_ids or [-1]),
                                               CameraStatusChange.changed_at < status_end)
               .order_by(CameraStatusChange.id).all())
    agents = {a.id: a for a in EdgeAgent.query.filter_by(organization_id=org_id).all()}
    out = []
    for cam in cams:
        segs = status_segments([c for c in changes if c.camera_id == cam.id], cam.status, cam.created_at,
                               start, status_end) if status_end > start else []
        runner = camera_agent(cam)
        recording = _recorded_ranges(agents.get(runner.id) if runner else None, cam.id, start, end)
        out.append({
            "camera_id": cam.id, "name": cam.name, "status": cam.status,
            "edge_agent_id": runner.id if runner else None,
            "recording_enabled": bool(cam.recording_enabled),
            "status_segments": [{"start": _iso(a), "end": _iso(b), "status": st or "unknown"} for a, b, st in segs],
            "events": [{"id": e.id, "type": e.type, "label": label_for(e.type), "severity": e.severity,
                        "occurred_at": _iso(e.occurred_at), "feedback": e.feedback,
                        "has_clip": bool(e.clip_path), "has_snapshot": bool(e.snapshot_path)}
                       for e in events if e.camera_id == cam.id],
            "recording": recording,
        })
    return jsonify({"window": {"start": _iso(start), "end": _iso(end)}, "cameras": out, "truncated": truncated})


def _recorded_ranges(agent: Optional[EdgeAgent], camera_id: int, start: datetime, end: datetime) -> dict[str, Any]:
    """Recorded footage the camera's edge agent reported in its last heartbeat, clipped to the window."""
    report = ((agent.delivery_json or {}).get("recordings") or {}) if agent else {}
    cam = report.get(str(camera_id)) if isinstance(report, dict) else None
    if not isinstance(cam, dict):
        return {"status": "not_reported", "ranges": []}
    ranges = []
    for pair in cam.get("ranges") or []:
        a, _ = parse_aware(pair[0], "range") if isinstance(pair, list) and len(pair) == 2 else (None, None)
        b, _ = parse_aware(pair[1], "range") if isinstance(pair, list) and len(pair) == 2 else (None, None)
        if a and b and b > start and a < end:
            ranges.append({"start": _iso(max(a, start)), "end": _iso(min(b, end))})
    return {"status": "reported", "ranges": ranges, "reported_at": (agent.delivery_json or {}).get("reported_at"),
            "oldest": cam.get("oldest"), "bytes": cam.get("bytes")}
