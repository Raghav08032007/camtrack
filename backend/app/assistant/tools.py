"""Phase 6: the assistant's tools. Every fact the assistant states comes from one of these.

Each tool reads CamTrack's own data for one organisation (the caller's, never another), and returns plain JSON:
the facts, already formatted the way an owner reads them (shop-local times like "14:05"), and `sources`, the
CamTrack pages where the same numbers can be checked. The tools only read. None creates, changes or deletes
anything, and none returns video frames or snapshots, so a cloud model given these tools never sees footage.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

from flask import current_app

from backend.app import metric_catalogue
from backend.app.accuracy_routes import NOTICE_TYPES
from backend.app.alerts import org_zone, to_local, utcnow
from backend.app.event_search import label_for
from backend.app.extensions import db
from backend.app.models import (AlertChannel, AlertDelivery, AlertRule, Camera, EdgeAgent, Event, Organization)
from backend.app.operational_logic import FLOW_TYPES
from backend.app.reports import period_bounds, period_events, period_report

PICTURE_PROBLEMS = {"blocked", "dark", "blurred", "moved", "frozen"}
SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


@dataclass
class Ctx:
    """Who is asking and the shop's clock. `now` is injectable so tests and the eval are repeatable."""
    org_id: int
    user_id: Optional[int] = None
    now: datetime = field(default_factory=utcnow)  # naive UTC, like the database
    org: Optional[Organization] = None
    zone: ZoneInfo = field(default_factory=lambda: ZoneInfo("Asia/Kolkata"))

    def __post_init__(self):
        self.org = self.org or db.session.get(Organization, self.org_id)
        self.zone = org_zone(self.org)

    def local(self, when: Optional[datetime]) -> Optional[datetime]:
        return to_local(when, self.zone) if when else None

    def today(self) -> date:
        return to_local(self.now, self.zone).date()


def hm(ctx: Ctx, when: Optional[datetime]) -> Optional[str]:
    loc = ctx.local(when)
    return loc.strftime("%H:%M") if loc else None


def day_label(d: date) -> str:
    return f"{d.day} {d.strftime('%b')} {d.year}"


def _kind(evt: Event) -> str:
    if evt.type in FLOW_TYPES:
        return "observation"
    if evt.type == "test_alert" or (evt.meta_json or {}).get("test"):
        return "test"
    if evt.type in NOTICE_TYPES:
        return "camera_notice"
    return "detection"


def _camera_by_name(ctx: Ctx, name: Optional[str]) -> Optional[Camera]:
    if not name:
        return None
    want = str(name).strip().lower()
    cams = Camera.query.filter_by(organization_id=ctx.org_id).all()
    for c in cams:
        if c.name.lower() == want:
            return c
    for c in cams:
        if want in c.name.lower() or c.name.lower() in want:
            return c
    return None


def _resolve_day(ctx: Ctx, day: Optional[str]) -> tuple[Optional[date], Optional[str]]:
    today = ctx.today()
    if not day or day == "today":
        return today, None
    if day == "yesterday":
        return today - timedelta(days=1), None
    try:
        d = date.fromisoformat(str(day))
    except ValueError:
        return None, "day must be today, yesterday or YYYY-MM-DD"
    if d > today:
        return None, "That day has not happened yet."
    return d, None


def _data_starts(ctx: Ctx) -> date:
    created = ctx.org.created_at if ctx.org and ctx.org.created_at else ctx.now
    return to_local(created, ctx.zone).date()


def _event_row(ctx: Ctx, e: Event) -> dict[str, Any]:
    loc = ctx.local(e.occurred_at)
    return {
        "event_id": e.id, "what": label_for(e.type), "type": e.type, "camera": e.camera.name if e.camera else None,
        "time": loc.strftime("%H:%M"), "day": day_label(loc.date()), "severity": e.severity,
        "rating": {"up": "correct", "down": "false alarm"}.get(e.feedback or "", "not rated"),
        "has_clip": bool(e.clip_path), "has_snapshot": bool(e.snapshot_path),
        "link": f"/events?event={e.id}",
    }


# -- tools ------------------------------------------------------------------------------------------------------
def shop_info(ctx: Ctx) -> dict[str, Any]:
    now = ctx.local(ctx.now)
    return {"shop": ctx.org.name if ctx.org else None, "timezone": ctx.zone.key, "today": day_label(now.date()),
            "weekday": now.strftime("%A"), "time_now": now.strftime("%H:%M"),
            "records_start": day_label(_data_starts(ctx)),
            "sources": [{"label": "Settings", "href": "/settings"}]}


def camera_health(ctx: Ctx) -> dict[str, Any]:
    cams = Camera.query.filter_by(organization_id=ctx.org_id).order_by(Camera.id).all()
    rows = []
    for c in cams:
        picture = c.health_state or "not checked yet"
        rows.append({
            "camera_id": c.id, "name": c.name, "connection": c.status,
            "picture": picture, "picture_detail": c.health_detail,
            "picture_problem": picture in PICTURE_PROBLEMS, "last_seen": hm(ctx, c.last_seen_at),
            "last_seen_day": day_label(ctx.local(c.last_seen_at).date()) if c.last_seen_at else None,
        })
    offline_after = int(current_app.config.get("CAMERA_OFFLINE_SECONDS", 90))
    pcs = []
    for a in EdgeAgent.query.filter_by(organization_id=ctx.org_id).order_by(EdgeAgent.id).all():
        hb = a.last_heartbeat_at
        pcs.append({"name": a.name, "last_heard": hm(ctx, hb),
                    "online": bool(hb and (ctx.now - hb).total_seconds() <= offline_after)})
    return {
        "cameras": rows, "cameras_total": len(rows),
        "online": [r["name"] for r in rows if r["connection"] == "online"],
        "offline": [r["name"] for r in rows if r["connection"] == "offline"],
        "picture_problems": [r["name"] for r in rows if r["picture_problem"]],
        "online_count": sum(1 for r in rows if r["connection"] == "online"),
        "offline_count": sum(1 for r in rows if r["connection"] == "offline"),
        "picture_problem_count": sum(1 for r in rows if r["picture_problem"]),
        "shop_pcs": pcs,
        "sources": [{"label": "Cameras & Sites", "href": "/sites"}],
    }


def alert_channels(ctx: Ctx) -> dict[str, Any]:
    from backend.app.alert_routes import _channel_ready  # imported here: alert_routes imports the alert engine
    rows = []
    for ch in AlertChannel.query.filter_by(organization_id=ctx.org_id).order_by(AlertChannel.id).all():
        ready = _channel_ready(ch)
        rows.append({"type": ch.type, "enabled": bool(ch.enabled), "ready": bool(ready["ready"] and ch.enabled),
                     "why_not": None if ch.enabled else "Turned off" if ready["ready"] else ready["why_not"],
                     "min_severity": ch.min_severity})
    configured = {r["type"] for r in rows}
    return {
        "channels": rows,
        "not_set_up": [t for t in ("telegram", "email", "web_push") if t not in configured],
        "sources": [{"label": "Settings: alerts", "href": "/settings"}],
    }


def setup_progress(ctx: Ctx) -> dict[str, Any]:
    cams = camera_health(ctx)
    chans = alert_channels(ctx)
    org = ctx.org_id
    steps = [
        ("shop_pc", EdgeAgent.query.filter_by(organization_id=org).count() > 0, "/sites", None),
        ("camera", cams["cameras_total"] > 0, "/cameras/new", None),
        ("cameras_online", cams["cameras_total"] > 0 and not cams["offline"], "/sites", cams["offline"] or None),
        ("picture_ok", cams["cameras_total"] > 0 and not cams["picture_problems"], "/sites",
         cams["picture_problems"] or None),
        ("alert_channel", any(c["ready"] for c in chans["channels"]), "/settings", None),
        ("rule", AlertRule.query.filter_by(organization_id=org, enabled=True).count() > 0, "/rules", None),
        ("test_alert", AlertDelivery.query.filter_by(organization_id=org, kind="test", status="sent").count() > 0,
         "/sites", None),
        ("rate_alerts", Event.query.filter(Event.organization_id == org, Event.feedback.isnot(None)).count() > 0,
         "/events", None),
    ]
    rows = [{"step": s, "done": bool(done), "link": href, "cameras": names} for s, done, href, names in steps]
    nxt = next((r for r in rows if not r["done"]), None)
    return {"steps": rows, "next_step": nxt, "all_done": nxt is None,
            "sources": [{"label": "Cameras & Sites", "href": "/sites"}, {"label": "Settings", "href": "/settings"},
                        {"label": "Rules", "href": "/rules"}]}


def period_summary(ctx: Ctx, period: str = "day", day: Optional[str] = "today",
                   camera: Optional[str] = None) -> dict[str, Any]:
    if period not in ("day", "week"):
        return {"error": "period must be day or week"}
    d, err = _resolve_day(ctx, day)
    if err:
        return {"error": err}
    first_day, _, _ = period_bounds(ctx.org, period, d)
    if first_day + timedelta(days=6 if period == "week" else 0) < _data_starts(ctx):
        return {"error": "no_data_before_account", "data_starts": day_label(_data_starts(ctx))}
    cam = _camera_by_name(ctx, camera) if camera else None
    if camera and not cam:
        return {"error": "no_such_camera", "camera": camera,
                "cameras": [c.name for c in Camera.query.filter_by(organization_id=ctx.org_id).all()]}
    rep = period_report(ctx.org_id, period, d)
    first, start, end = period_bounds(ctx.org, period, d)
    events = [e for e in period_events(ctx.org_id, start, end) if not cam or e.camera_id == cam.id]
    kinds = Counter(_kind(e) for e in events)
    detections = [e for e in events if _kind(e) == "detection"]
    hours = Counter(ctx.local(e.occurred_at).hour for e in detections)
    busiest = None
    if hours:
        h, n = max(hours.items(), key=lambda kv: (kv[1], -kv[0]))
        busiest = {"from": f"{h:02d}:00", "to": f"{(h + 1) % 24:02d}:00", "detections": n}
    crossings = Counter((e.meta_json or {}).get("direction") or "unknown" for e in events if e.type == "line_cross")
    fb = Counter(e.feedback or "unrated" for e in detections)
    by_type = Counter(e.type for e in events)
    last_day = first + timedelta(days=6 if period == "week" else 0)
    q = f"period={period}&date={first.isoformat()}"
    return {
        "period": period, "first_day": day_label(first), "last_day": day_label(last_day),
        "camera": cam.name if cam else None, "complete": rep["complete"],
        "total_events": len(events),
        "detections": kinds.get("detection", 0), "camera_notices": kinds.get("camera_notice", 0),
        "test_alerts": kinds.get("test", 0), "service_observations": kinds.get("observation", 0),
        "by_type": [{"type": t, "what": label_for(t), "count": n} for t, n in by_type.most_common()],
        "by_camera": [r for r in rep["by_camera"] if not cam or r["camera_id"] == cam.id],
        "busiest_hour": busiest,
        "line_crossings": {"total": sum(crossings.values()), "in": crossings.get("in", 0),
                           "out": crossings.get("out", 0)},
        "ratings": {"correct": fb.get("up", 0), "false_alarm": fb.get("down", 0), "not_rated": fb.get("unrated", 0)},
        "camera_notices_list": [_event_row(ctx, e) for e in events if _kind(e) == "camera_notice"][:10],
        "sources": [{"label": f"Report: {day_label(first)}" + (f" to {day_label(last_day)}" if period == "week" else ""),
                     "href": f"/reports?{q}"},
                    {"label": "These events", "href": f"/events?start={rep['start']}&end={rep['end']}"
                     + (f"&camera_id={cam.id}" if cam else "")}],
    }


def latest_events(ctx: Ctx, limit: int = 5, kind: str = "detection", event_type: Optional[str] = None,
                  camera: Optional[str] = None, unrated_only: bool = False, min_severity: Optional[str] = None,
                  with_clip: bool = False, days: int = 7) -> dict[str, Any]:
    limit = max(1, min(int(limit or 5), 20))
    days = max(1, min(int(days or 7), 31))
    q = Event.query.filter(Event.organization_id == ctx.org_id, Event.occurred_at >= ctx.now - timedelta(days=days))
    cam = _camera_by_name(ctx, camera) if camera else None
    if camera and not cam:
        return {"error": "no_such_camera", "camera": camera}
    if cam:
        q = q.filter(Event.camera_id == cam.id)
    if event_type:
        q = q.filter(Event.type == event_type)
    if unrated_only:
        q = q.filter(Event.feedback.is_(None))
    if with_clip:
        q = q.filter(Event.clip_path.isnot(None))
    rows = []
    for e in q.order_by(Event.occurred_at.desc(), Event.id.desc()).limit(500):
        if kind != "any" and _kind(e) != kind:
            continue
        if min_severity and SEVERITY_RANK.get(e.severity, 1) < SEVERITY_RANK.get(min_severity, 0):
            continue
        rows.append(_event_row(ctx, e))
        if len(rows) >= limit:
            break
    return {"events": rows, "found": len(rows), "looked_back_days": days,
            "sources": [{"label": "Alerts & Clips", "href": "/events"}]
            + [{"label": f"{r['what']} at {r['time']}", "href": r["link"]} for r in rows[:3]]}


def event_detail(ctx: Ctx, event_id: int) -> dict[str, Any]:
    try:
        eid = int(event_id)
    except (TypeError, ValueError):
        return {"error": "event_id must be a number"}
    e = Event.query.filter_by(id=eid, organization_id=ctx.org_id).first()
    if not e:
        return {"error": "not_found"}
    row = _event_row(ctx, e)
    m = metric_catalogue.metric(e.type)
    deliveries = []
    for d in AlertDelivery.query.filter_by(organization_id=ctx.org_id, event_id=e.id).order_by(AlertDelivery.id):
        deliveries.append({"rule": d.rule_name, "channel": d.channel_type, "status": d.status,
                           "held_back_because": d.reason if d.status == "suppressed" else None,
                           "seconds_to_send": round(d.latency_s, 1) if d.latency_s is not None else None,
                           "error": d.error})
    meta = e.meta_json or {}
    measured = {k: meta[k] for k in ("count", "dwell_seconds", "queue_length", "unstaffed_seconds", "direction",
                                     "hourly_count", "zone_name", "zone") if k in meta}
    return {
        "event": row, "measured": measured,
        "metric": {"definition": m["definition"], "comes_from": m["source"],
                   "status": metric_catalogue.status_for(m)} if m else None,
        "alert_messages": deliveries,
        "rules_that_sent": sorted({d["rule"] for d in deliveries if d["status"] == "sent" and d["rule"]}),
        "sources": [{"label": f"{row['what']} at {row['time']}", "href": row["link"]}],
    }


def rules_overview(ctx: Ctx, days: int = 7) -> dict[str, Any]:
    from backend.app.alert_routes import rule_stats
    days = max(1, min(int(days or 7), 30))
    stats = {s["rule_id"]: s for s in rule_stats(ctx.org_id, days) if s["rule_id"]}
    cams = {c.id: c.name for c in Camera.query.filter_by(organization_id=ctx.org_id).all()}
    rows = []
    for r in AlertRule.query.filter_by(organization_id=ctx.org_id).order_by(AlertRule.id).all():
        s = stats.get(r.id, {})
        types = r.event_types or []
        rows.append({
            "name": r.name, "on": bool(r.enabled),
            "watches": ["every event type"] if "*" in types else [label_for(t) for t in types],
            "cameras": [cams.get(c, f"Camera {c}") for c in (r.camera_ids or [])] or ["all cameras"],
            "min_severity": r.min_severity,
            "messages_sent": s.get("messages_sent", 0), "events_alerted": s.get("events_alerted", 0),
            "rated_correct": s.get("useful", 0), "rated_false_alarm": s.get("false_alarm", 0),
            "not_rated": s.get("unrated", 0), "held_back": s.get("held_back", {}), "failed": s.get("failed", 0),
        })
    return {"rules": rows, "last_days": days, "on": [r["name"] for r in rows if r["on"]],
            "off": [r["name"] for r in rows if not r["on"]], "on_count": sum(1 for r in rows if r["on"]),
            "off_count": sum(1 for r in rows if not r["on"]),
            "sources": [{"label": "Rules", "href": "/rules"}]}


def explain_metric(ctx: Ctx, event_type: str) -> dict[str, Any]:
    m = metric_catalogue.metric(str(event_type or "").strip())
    if not m:
        return {"error": "unknown_metric", "known": [x["id"] for x in metric_catalogue.catalogue()]}
    return {"id": m["id"], "name": m["label"], "definition": m["definition"], "counted_in": m["unit"],
            "comes_from": m["source"], "status": metric_catalogue.status_for(m),
            "measured_values": [f["label"] for f in m.get("fields", [])],
            "sources": [{"label": "Rules: what CamTrack measures", "href": "/rules"}]}


def bill_gate_checks(ctx: Ctx) -> dict[str, Any]:
    """Counts of bill (POS) and gate checks per rule and the owner's marks. Owner and managers only."""
    from backend.app.exceptions_routes import summary_for_assistant
    from backend.app.models import User
    user = db.session.get(User, ctx.user_id) if ctx.user_id else None
    if user is not None and user.role not in ("owner", "manager"):
        return {"error": "not_allowed"}
    return {**summary_for_assistant(ctx.org_id), "sources": [{"label": "Bill & gate checks", "href": "/checks"}]}


def search_events(ctx: Ctx, query: str = "") -> dict[str, Any]:
    """The Phase 10 plain-language search: which filters it used, which words it could not use, and the matches."""
    from urllib.parse import quote

    from backend.app import smart_search
    from backend.app.models import User
    user = db.session.get(User, ctx.user_id) if ctx.user_id else None
    res = smart_search.run(str(query or "")[:200], ctx.org_id, limit=5, now_utc=ctx.now)
    plates_ok = user is None or user.role in ("owner", "manager")
    if not plates_ok and ("plate" in res["filters"] or "plate_suffix" in res["filters"]):
        return {"error": "not_allowed"}
    rows = []
    for d in res["events"]:
        e = db.session.get(Event, d["id"])
        if e is not None:
            rows.append(_event_row(ctx, e))
    link = "/events?q=" + quote(str(query or "")[:200])
    return {"total": res["total"], "understood": [c["label"] for c in res["understood"]],
            "not_understood": res["not_understood"], "events": rows,
            "sources": [{"label": "Search results", "href": link}]
            + [{"label": f"{r['what']} at {r['time']}", "href": r["link"]} for r in rows[:3]]}


TOOLS: dict[str, dict[str, Any]] = {
    "shop_info": {
        "fn": shop_info,
        "description": "The shop's name, time zone, today's date and time there, and the first day CamTrack has "
                       "records for.",
        "params": {},
    },
    "camera_health": {
        "fn": camera_health,
        "description": "Every camera's connection (online/offline/degraded), picture check (ok, dark, blurred, "
                       "blocked, moved, frozen) and when it was last seen, plus whether each shop PC is online.",
        "params": {},
    },
    "setup_progress": {
        "fn": setup_progress,
        "description": "The owner's setup checklist in order (shop PC paired, camera added, cameras online, "
                       "picture ok, alert channel ready, a rule on, test alert sent, alerts rated) and the next step.",
        "params": {},
    },
    "period_summary": {
        "fn": period_summary,
        "description": "Counts for one day or one week (Monday to Sunday) in the shop's time: total events, "
                       "detections, camera notices, counts by type and by camera, busiest hour, counting-line "
                       "crossings in and out, and how the owner rated detections. Optional camera name filter.",
        "params": {
            "period": {"type": "string", "enum": ["day", "week"]},
            "day": {"type": "string", "description": "today, yesterday or YYYY-MM-DD (for a week: any day in it)"},
            "camera": {"type": "string", "description": "Camera name, to count only that camera"},
        },
    },
    "latest_events": {
        "fn": latest_events,
        "description": "The most recent events, newest first, over the last N days. kind: detection (default), "
                       "camera_notice, test or any. Filters: event_type, camera, unrated_only, min_severity, "
                       "with_clip.",
        "params": {
            "limit": {"type": "integer", "minimum": 1, "maximum": 20},
            "kind": {"type": "string", "enum": ["detection", "camera_notice", "test", "any"]},
            "event_type": {"type": "string"},
            "camera": {"type": "string"},
            "unrated_only": {"type": "boolean"},
            "min_severity": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
            "with_clip": {"type": "boolean"},
            "days": {"type": "integer", "minimum": 1, "maximum": 31},
        },
    },
    "event_detail": {
        "fn": event_detail,
        "description": "One event: what, where, when, the measured values, what the event type means and where "
                       "it comes from, and every alert message about it (rule, channel, sent or held back and why).",
        "params": {"event_id": {"type": "integer"}},
        "required": ["event_id"],
    },
    "rules_overview": {
        "fn": rules_overview,
        "description": "Every alert rule: on or off, what it watches, cameras, and over the last N days how many "
                       "messages it sent and how the owner rated them (correct / false alarm).",
        "params": {"days": {"type": "integer", "minimum": 1, "maximum": 30}},
    },
    "explain_metric": {
        "fn": explain_metric,
        "description": "What an event type means, what it is counted in, where it comes from, and how far it is "
                       "proven (REAL / BETA / EXPERIMENTAL).",
        "params": {"event_type": {"type": "string",
                                  "enum": [m["id"] for m in metric_catalogue.METRICS]}},
        "required": ["event_type"],
    },
    "search_events": {
        "fn": search_events,
        "description": "Search the shop's events in plain words (what happened, camera, time such as 'yesterday "
                       "evening', severity, rating, number plate). Returns the filters it understood, the words it "
                       "could not use, how many events matched and the latest five.",
        "params": {"query": {"type": "string", "description": "the owner's words"}},
        "required": ["query"],
    },
    "bill_gate_checks": {
        "fn": bill_gate_checks,
        "description": "Bill (POS) and gate-register checks: how many moments are listed for the owner to look at "
                       "because the bill or register and the camera disagree, per rule, and how the owner marked "
                       "them (real problem / nothing wrong). Counts only: never who, never a verdict.",
        "params": {},
    },
    "alert_channels": {
        "fn": alert_channels,
        "description": "Where alerts are sent (Telegram, email, browser): which are set up, turned on and ready, "
                       "and why not.",
        "params": {},
    },
}


def run_tool(ctx: Ctx, name: str, args: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    spec = TOOLS.get(name)
    if not spec:
        return {"error": f"unknown tool {name}"}
    args = {k: v for k, v in (args or {}).items() if k in spec["params"]}
    fn: Callable[..., dict[str, Any]] = spec["fn"]
    try:
        return fn(ctx, **args)
    except (TypeError, ValueError) as exc:
        return {"error": f"bad arguments: {exc}"}


def json_schema(name: str) -> dict[str, Any]:
    spec = TOOLS[name]
    return {"type": "object", "properties": spec["params"], "required": spec.get("required", []),
            "additionalProperties": False}
