"""Phase 4: daily and weekly reports that match the event log exactly.

A report covers a calendar day or an ISO week (Monday to Sunday) in the shop's own time zone, as a half-open
window [start, end) in UTC. Its events come from event_search.filtered_events with that window, which is the
same query the Events page pages through, so the report's total and the Events page's total for the same
window are the same number by construction; tests/test_phase4_reports.py checks it, including across
midnight and daylight-saving changes. The report also carries a fingerprint of the event ids it counted.
"""

from __future__ import annotations

import csv
import hashlib
import io
from collections import Counter
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any, Optional

from backend.app import csv_safe
from backend.app.accuracy_routes import NOTICE_TYPES, status_segments
from backend.app.alerts import FLOW_TYPES, local_day_bounds, org_zone, to_local, utcnow
from backend.app.event_search import filtered_events, label_for
from backend.app.extensions import db
from backend.app.models import AlertDelivery, Camera, CameraStatusChange, Event, Organization

PERIOD_DAYS = {"day": 1, "week": 7}


def period_bounds(org: Optional[Organization], period: str, day: date) -> tuple[date, datetime, datetime]:
    """(first local day, start UTC, end UTC). A week starts on the Monday of the week containing `day`."""
    zone = org_zone(org)
    first = day - timedelta(days=day.weekday()) if period == "week" else day
    start, _ = local_day_bounds(first, zone)
    _, end = local_day_bounds(first + timedelta(days=PERIOD_DAYS[period] - 1), zone)
    return first, start, end


def _iso(dt: datetime) -> str:
    return dt.isoformat() + "Z"


def _pct(values: list[float], q: float) -> Optional[float]:
    if not values:
        return None
    vals = sorted(values)
    k = max(0, min(len(vals) - 1, int(round(q * (len(vals) - 1)))))
    return round(vals[k], 3)


def period_events(org_id: int, start: datetime, end: datetime) -> list[Event]:
    query, err = filtered_events(org_id, {"start": _iso(start), "end": _iso(end)})
    if err:  # only possible for a bad window, which period_bounds never makes
        raise ValueError(err)
    return query.order_by(Event.occurred_at.asc(), Event.id.asc()).all()


def _kind(evt: Event) -> str:
    if evt.type in FLOW_TYPES:
        return "observation"
    if evt.type == "test_alert" or (evt.meta_json or {}).get("test"):
        return "test"
    if evt.type in NOTICE_TYPES:
        return "camera_notice"
    return "detection"


def _uptime(org_id: int, start: datetime, end: datetime) -> list[dict[str, Any]]:
    stop = min(end, utcnow())
    out = []
    for cam in Camera.query.filter_by(organization_id=org_id).order_by(Camera.id).all():
        changes = CameraStatusChange.query.filter_by(camera_id=cam.id).order_by(CameraStatusChange.id).all()
        secs: Counter = Counter()
        for a, b, status in status_segments(changes, cam.status, cam.created_at, start, stop) if stop > start else []:
            secs[status or "unknown"] += (b - a).total_seconds()
        total = sum(secs.values())
        out.append({"camera_id": cam.id, "camera": cam.name, "seconds_covered": round(total),
                    "online_pct": round(100 * secs["online"] / total, 1) if total else None,
                    "offline_seconds": round(secs["offline"]), "unknown_seconds": round(secs["unknown"])})
    return out


def _alerts(org_id: int, events: list[Event], start: datetime, end: datetime) -> dict[str, Any]:
    ids = [e.id for e in events]
    rows: list[AlertDelivery] = []
    for i in range(0, len(ids), 500):
        rows += AlertDelivery.query.filter(AlertDelivery.kind == "alert",
                                           AlertDelivery.event_id.in_(ids[i:i + 500])).all()
    notices = AlertDelivery.query.filter(AlertDelivery.organization_id == org_id, AlertDelivery.kind == "notice",
                                         AlertDelivery.created_at >= start, AlertDelivery.created_at < end).all()
    by_channel: dict[str, dict[str, Any]] = {}
    for r in rows:
        c = by_channel.setdefault(r.channel_type or "none", {"sent": 0, "failed": 0, "pending": 0,
                                                             "suppressed": 0, "latencies": []})
        c[r.status if r.status in ("sent", "failed", "suppressed") else "pending"] += 1
        if r.status == "sent" and r.latency_s is not None:
            c["latencies"].append(r.latency_s)
    for c in by_channel.values():
        lat = c.pop("latencies")
        c["latency_s"] = {"n": len(lat), "median": round(median(lat), 3) if lat else None, "p95": _pct(lat, 0.95)}
    by_rule = Counter(r.rule_name or "deleted rule" for r in rows if r.status == "sent")
    held = Counter(r.reason or "unknown" for r in rows if r.status == "suppressed")
    rules: dict[str, dict[str, Any]] = {}
    for r in rows:
        if r.status not in ("sent", "suppressed"):
            continue
        entry = rules.setdefault(r.rule_name or "deleted rule", {"sent": 0, "held_back": {}})
        if r.status == "sent":
            entry["sent"] += 1
        else:
            entry["held_back"][r.reason or "unknown"] = entry["held_back"].get(r.reason or "unknown", 0) + 1
    alerted = {r.event_id for r in rows if r.status == "sent"}
    return {"events_alerted": len(alerted), "messages_sent": sum(1 for r in rows if r.status == "sent"),
            "by_channel": by_channel, "sent_by_rule": dict(by_rule.most_common()), "held_back": dict(held),
            "by_rule": dict(sorted(rules.items())),
            "system_notices_sent": sum(1 for r in notices if r.status == "sent")}


def period_report(org_id: int, period: str, day: date) -> dict[str, Any]:
    if period not in PERIOD_DAYS:
        raise ValueError("period must be day or week")
    org = db.session.get(Organization, org_id)
    zone = org_zone(org)
    first, start, end = period_bounds(org, period, day)
    events = period_events(org_id, start, end)
    cams = {c.id: c.name for c in Camera.query.filter_by(organization_id=org_id).all()}
    kinds = Counter(_kind(e) for e in events)
    detections = [e for e in events if _kind(e) == "detection"]
    hours = Counter(to_local(e.occurred_at, zone).hour for e in detections)
    fb = Counter(e.feedback or "unrated" for e in detections)
    by_type = Counter(e.type for e in events)
    now = utcnow()
    return {
        "organization": org.name if org else "",
        "period": period,
        "first_day": first.isoformat(),
        "last_day": (first + timedelta(days=PERIOD_DAYS[period] - 1)).isoformat(),
        "timezone": zone.key,
        "start": _iso(start),
        "end": _iso(end),
        "hours_in_period": round((end - start).total_seconds() / 3600, 2),
        "complete": now >= end,
        "generated_at": _iso(now),
        "events_page_query": {"start": _iso(start), "end": _iso(end)},
        "total_events": len(events),
        "event_ids_sha256": hashlib.sha256(",".join(str(e.id) for e in sorted(events, key=lambda e: e.id))
                                           .encode()).hexdigest(),
        "by_kind": {k: kinds.get(k, 0) for k in ("detection", "camera_notice", "test", "observation")},
        "by_type": [{"type": t, "label": label_for(t), "count": n} for t, n in by_type.most_common()],
        "by_camera": [{"camera_id": cid, "camera": cams.get(cid, f"Camera {cid}"), "count": n}
                      for cid, n in Counter(e.camera_id for e in events).most_common()],
        "by_severity": dict(Counter(e.severity for e in events)),
        "detections_by_local_hour": [hours.get(h, 0) for h in range(24)],
        "feedback": {"useful": fb.get("up", 0), "false_alarm": fb.get("down", 0), "unrated": fb.get("unrated", 0)},
        "alerts": _alerts(org_id, events, start, end),
        "camera_uptime": _uptime(org_id, start, end),
    }


def report_text(rep: dict[str, Any]) -> str:
    """Short plain-text version for Telegram and email."""
    when = rep["first_day"] if rep["period"] == "day" else f"{rep['first_day']} to {rep['last_day']}"
    k, fb, al = rep["by_kind"], rep["feedback"], rep["alerts"]
    lines = [f"{'Daily' if rep['period'] == 'day' else 'Weekly'} report, {when} ({rep['timezone']})",
             f"Events: {rep['total_events']} (detections {k['detection']}, camera notices {k['camera_notice']}, "
             f"tests {k['test']}, observations {k['observation']})"]
    top = [f"{t['label']} {t['count']}" for t in rep["by_type"] if t["type"] not in FLOW_TYPES][:4]
    if top:
        lines.append("Most common: " + ", ".join(top))
    lines.append(f"Alerts sent: {al['messages_sent']} message(s) for {al['events_alerted']} event(s)")
    held_words = {"cooldown": "cool-down", "quiet_hours": "quiet hours", "below_channel_minimum": "channel minimum",
                  "already_sent_by_rule": "sent by another rule", "no_channel": "no channel"}
    for name, r in list((al.get("by_rule") or {}).items())[:8]:
        held = ", ".join(f"{n} {held_words.get(k, k)}" for k, n in r["held_back"].items())
        lines.append(f"Rule {name}: {r['sent']} sent" + (f", held back {held}" if held else ""))
    lines.append(f"Your ratings: {fb['useful']} useful, {fb['false_alarm']} false alarm, {fb['unrated']} not rated")
    down = [c for c in rep["camera_uptime"] if c["online_pct"] is not None and c["online_pct"] < 99]
    for c in down[:3]:
        lines.append(f"{c['camera']} online {c['online_pct']}% of the time")
    if not rep["complete"]:
        lines.append("Period not finished yet: figures so far.")
    return "\n".join(lines)


def report_csv(org_id: int, rep: dict[str, Any]) -> str:
    """One row per event, in the shop's local time: the same rows as the Events page for this window."""
    org = db.session.get(Organization, org_id)
    zone = org_zone(org)
    start = datetime.fromisoformat(rep["start"].rstrip("Z"))
    end = datetime.fromisoformat(rep["end"].rstrip("Z"))
    cams = {c.id: c.name for c in Camera.query.filter_by(organization_id=org_id).all()}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["event_id", f"local_time ({zone.key})", "utc_time", "kind", "type", "label", "camera", "severity",
                "rating"])
    for e in period_events(org_id, start, end):
        w.writerow(csv_safe.row([e.id, to_local(e.occurred_at, zone).strftime("%Y-%m-%d %H:%M:%S"),
                                 _iso(e.occurred_at), _kind(e), e.type, label_for(e.type),
                                 cams.get(e.camera_id, e.camera_id), e.severity,
                                 {"up": "useful", "down": "false alarm"}.get(e.feedback or "", "")]))
    return buf.getvalue()
