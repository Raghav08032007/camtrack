"""Phase 2: accuracy of a live run, measured from the owner's 👍/👎 reviews of alerts.

Only rated alerts count. Hours "covered" are the hours a camera was reported online (from the camera status
history); time it was offline, degraded or of unknown status is left out, so false alerts per day can only be
overstated, never understated. A camera's figures are ready for the status gate only when every alert in the
window has been rated and the camera was online for at least 24 hours of it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.models import Camera, CameraStatusChange, EdgeAgent, Event
from edge_core.accuracy import REAL_MIN_LIVE_HOURS, false_alerts_per_day, percentile
from edge_core.ledger import compress_ranges, expand_ranges

accuracy_bp = Blueprint("accuracy", __name__, url_prefix="/api/accuracy")

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}
# Notices about the system itself, not detections: kept out of detection precision and false-alert figures.
NOTICE_TYPES = frozenset({"camera_health", "camera_dark_blocked", "camera_blurred", "camera_moved", "test_alert"})
LATENCY_KEYS = ("process_ms", "upload_delay_s", "notify_delay_s")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _parse(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def status_segments(changes: list[CameraStatusChange], current_status: str, created_at: Optional[datetime],
                    start: datetime, end: datetime) -> list[tuple[datetime, datetime, Optional[str]]]:
    """Cut [start, end) into (from, to, status) pieces from a camera's status changes; None = unknown.

    `changes` must be in the order they were recorded. A change time earlier than the one before it is
    treated as happening at that earlier change's time, so the order of events is never reversed.
    Time before the camera was added is left out.
    """
    begin = max(start, created_at) if created_at else start
    if begin >= end:
        return []
    timeline, last = [], None
    for c in changes:
        at = c.changed_at if last is None else max(c.changed_at, last)
        timeline.append((at, c.status, c.previous))
        last = at
    before = [t for t in timeline if t[0] <= begin]
    inside = [t for t in timeline if begin < t[0] < end]
    if before:
        state: Optional[str] = before[-1][1]
    elif inside:
        state = inside[0][2]  # None on the migration's starting row: unknown before it
    else:
        state = current_status
    pieces: list[tuple[datetime, datetime, Optional[str]]] = []
    t = begin
    for at, status, _prev in inside + [(end, None, None)]:
        if at > t:
            if pieces and pieces[-1][2] == state:
                pieces[-1] = (pieces[-1][0], at, state)
            else:
                pieces.append((t, at, state))
        state, t = status, max(t, at)
    return pieces


def coverage_hours(changes: list[CameraStatusChange], current_status: str, created_at: Optional[datetime],
                   start: datetime, end: datetime) -> dict[str, float]:
    """Split [start, end) into online / not-online / unknown hours from a camera's status changes."""
    secs = {"online": 0.0, "not_online": 0.0, "unknown": 0.0}
    for a, b, state in status_segments(changes, current_status, created_at, start, end):
        secs["unknown" if state is None else "online" if state == "online" else "not_online"] += (b - a).total_seconds()
    return {k: v / 3600.0 for k, v in secs.items()}


def _tally(alerts: list[Event], covered_hours: Optional[float]) -> dict[str, Any]:
    up = sum(1 for e in alerts if e.feedback == "up")
    down = sum(1 for e in alerts if e.feedback == "down")
    rated = up + down
    fa = false_alerts_per_day(down, covered_hours) if rated and covered_hours else None
    return {"alerts": len(alerts), "rated_correct": up, "rated_wrong": down, "unrated": len(alerts) - rated,
            "precision": round(up / rated, 4) if rated else None, "false_alerts_per_day": fa}


def _notice_ratings(notices: list[Event]) -> dict[str, Any]:
    """👍/👎 for camera notices (blocked, blurred, moved...), kept apart from detection figures."""
    tally = _tally(notices, None)
    tally.pop("false_alerts_per_day")
    return tally


@accuracy_bp.get("/live-run")
@jwt_required()
def live_run():
    org_id = int(get_jwt()["org_id"])
    now = _utcnow()
    start = _parse(request.args.get("start"))
    end = min(_parse(request.args.get("end")) or now, now)  # hours that have not happened yet are not covered
    if start is None or end <= start:
        return jsonify({"error": "Give start (and optionally end) as ISO times in the past, with start before end."}), 400
    if end - start > timedelta(days=31):
        return jsonify({"error": "The window can be at most 31 days."}), 400
    sev = (request.args.get("min_severity") or "medium").lower()
    if sev not in SEVERITY_RANK:
        return jsonify({"error": f"min_severity must be one of {', '.join(SEVERITY_RANK)}."}), 400
    min_rank = SEVERITY_RANK[sev]
    window_h = (end - start).total_seconds() / 3600.0

    events = (Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= start, Event.occurred_at < end)
              .order_by(Event.occurred_at).all())
    changes = (CameraStatusChange.query.filter(CameraStatusChange.organization_id == org_id,
                                               CameraStatusChange.changed_at < end)
               .order_by(CameraStatusChange.id).all())
    cameras_out, all_alerts = [], []
    by_type_alerts: dict[str, list[Event]] = {}
    lat: dict[str, list[float]] = {k: [] for k in LATENCY_KEYS}

    for cam in Camera.query.filter_by(organization_id=org_id).order_by(Camera.id).all():
        cov = coverage_hours([c for c in changes if c.camera_id == cam.id], cam.status, cam.created_at, start, end)
        covered = cov["online"]
        cam_events = [e for e in events if e.camera_id == cam.id]
        notices = [e for e in cam_events if e.type in NOTICE_TYPES]
        alerts = [e for e in cam_events
                  if e.type not in NOTICE_TYPES and SEVERITY_RANK.get(e.severity, 2) >= min_rank]
        all_alerts.extend(alerts)
        per_type: dict[str, list[Event]] = {}
        for e in alerts:
            per_type.setdefault(e.type, []).append(e)
            by_type_alerts.setdefault(e.type, []).append(e)
            m = (e.meta_json or {}).get("latency") or {}
            for key in LATENCY_KEYS:
                if isinstance(m.get(key), (int, float)) and not isinstance(m.get(key), bool):
                    lat[key].append(float(m[key]))
        tally = _tally(alerts, covered)
        not_ready = []
        if tally["unrated"]:
            not_ready.append(f"{tally['unrated']} alert(s) not yet rated")
        if covered < REAL_MIN_LIVE_HOURS:
            not_ready.append(f"online {covered:.1f} h of the {REAL_MIN_LIVE_HOURS:.0f} h needed")
        cameras_out.append({
            "camera_id": cam.id, "name": cam.name,
            "online_hours": round(covered, 2), "not_online_hours": round(cov["not_online"], 2),
            "unknown_status_hours": round(cov["unknown"], 2), **tally,
            "health_notices": len(notices),
            "notice_ratings": _notice_ratings(notices),
            "gate_ready": not not_ready,
            "not_ready_because": not_ready or None,
            "by_type": {t: _tally(v, covered) for t, v in sorted(per_type.items())},
        })

    by_type = {}
    for t, v in sorted(by_type_alerts.items()):
        tally = _tally(v, None)
        tally.pop("false_alerts_per_day")  # per camera only: online hours differ between cameras
        by_type[t] = tally

    return jsonify({
        "window": {"start": start.isoformat() + "Z", "end": end.isoformat() + "Z", "hours": round(window_h, 2)},
        "min_severity": sev,
        "cameras": cameras_out,
        "by_type": by_type,
        "latency": {k: {"n": len(v), "p50": percentile(v, 50), "p95": percentile(v, 95)} for k, v in lat.items()},
        "totals": {"alerts": len(all_alerts),
                   "unrated": sum(1 for e in all_alerts if e.feedback not in ("up", "down"))},
        "note": "Only alerts rated 👍/👎 count. False alerts per day are per camera, over the hours it was online; "
                "offline, degraded and unknown-status time is not counted as covered.",
    })


@accuracy_bp.get("/delivery")
@jwt_required()
def delivery():
    """Phase 3: did every event an edge agent recorded reach the server?

    From the agent's last heartbeat: its ledger's last sequence number, the numbers still queued on the
    agent and the numbers the server refused. Every other number up to the last one must be on the
    server; any that is not is lost, and is listed.
    """
    org_id = int(get_jwt()["org_id"])
    out = []
    for agent in EdgeAgent.query.filter_by(organization_id=org_id).order_by(EdgeAgent.id).all():
        rep = agent.delivery_json or {}
        item: dict[str, Any] = {"agent_id": agent.id, "name": agent.name, "reported_at": rep.get("reported_at"),
                                "clock_skew_s": agent.clock_skew_s}
        ledger = rep.get("ledger")
        if not ledger:
            item.update({"status": "no_report", "lost": None})
            out.append(item)
            continue
        last_seq = int(rep.get("last_seq") or 0)
        received = {int(s) for (s,) in db.session.query(Event.agent_seq).filter(
            Event.organization_id == org_id, Event.agent_ledger == ledger, Event.agent_seq.isnot(None))}
        pending = expand_ranges(rep.get("pending_ranges") or [])
        rejected = expand_ranges(rep.get("rejected_ranges") or [])
        expected = set(range(1, last_seq + 1))
        missing = expected - received - pending - rejected
        item.update({
            "status": "ok" if not missing else "events_lost",
            "ledger": ledger, "last_seq": last_seq,
            "received": len(received & expected), "received_after_report": len(received - expected),
            "pending": len(pending - received), "rejected": len(rejected - received),
            "lost": len(missing), "lost_ranges": compress_ranges(missing)[:50],
            "clips_dropped": rep.get("clips_dropped", 0), "snapshots_dropped": rep.get("snapshots_dropped", 0),
            "oldest_pending_s": rep.get("oldest_pending_s"), "queue_bytes": rep.get("queue_bytes"),
        })
        out.append(item)
    return jsonify({"agents": out,
                    "note": "Lost = numbered by the agent, not on the server, not queued on the agent and not "
                            "refused by the server. Figures are as of each agent's last heartbeat."})
