"""Phase 4: the alerts engine. Events in, alerts out, every step recorded.

1. evaluate_event(): when an event is stored, each enabled rule of the shop is checked (type, camera, zone,
   severity, weekly schedule in the shop's time zone, measured value, N events in a window). A matching rule
   queues one AlertDelivery per channel, or records why it held the alert back (cool-down, quiet hours, the
   channel's minimum severity, already sent by another rule, no channel set up). Nothing is sent here, so a slow
   channel never delays the shop PC's upload.
2. dispatch_pending(): a background worker sends queued deliveries, retries channel failures with back-off
   (Telegram's retry_after is honoured), and records when each channel accepted the message.
3. queue_notice(): system notices (shop PC offline, back online) and reports use the same log and channels.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Flask, current_app

from backend.app import channels
from backend.app.extensions import db
from backend.app.metric_catalogue import field_ids
from backend.app.models import AlertChannel, AlertDelivery, AlertRule, Camera, Event, Organization, Zone
from backend.app.operational_logic import FLOW_TYPES  # metadata-only service observations: never alerts

logger = logging.getLogger(__name__)

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}
DEFAULT_RULE_NAME = "Every alert at medium or above"
RETRY_DELAYS_S = (5, 15, 60, 300)
MAX_ATTEMPTS = len(RETRY_DELAYS_S) + 1
LATE_NOTE_AFTER_S = 300
STUCK_SENDING_MIN = 10
DEFAULT_TZ = "Asia/Kolkata"


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# -- the shop's clock -------------------------------------------------------------------------------------------
def org_zone(org: Optional[Organization]) -> ZoneInfo:
    try:
        return ZoneInfo((org.timezone if org else None) or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TZ)


def to_local(when_utc: datetime, zone: ZoneInfo) -> datetime:
    return when_utc.replace(tzinfo=timezone.utc).astimezone(zone)


def in_quiet_hours(org: Optional[Organization], when_utc: datetime) -> bool:
    if not org or org.quiet_hours_start is None or org.quiet_hours_end is None:
        return False
    h = to_local(when_utc, org_zone(org)).hour
    s, e = int(org.quiet_hours_start), int(org.quiet_hours_end)
    if s == e:
        return False
    return s <= h < e if s < e else (h >= s or h < e)


def _minutes(hhmm: str) -> int:
    hh, mm = str(hhmm).split(":")
    return int(hh) * 60 + int(mm)


def schedule_allows(schedule: dict[str, Any], local: datetime) -> bool:
    """{} = always. Otherwise days (0 = Monday) and a start-end time; an end before the start runs past
    midnight, and the part after midnight belongs to the day it started."""
    if not schedule:
        return True
    days = schedule.get("days")
    days = set(range(7)) if days in (None, []) else {int(d) for d in days}
    start, end = _minutes(schedule.get("start", "00:00")), _minutes(schedule.get("end", "24:00"))
    now_m = local.hour * 60 + local.minute
    if start <= end:
        return local.weekday() in days and start <= now_m < end
    if now_m >= start:
        return local.weekday() in days
    return now_m < end and (local.weekday() - 1) % 7 in days


def validate_rule(data: dict[str, Any], org_id: int) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    """Clean an owner's rule (API input). Returns (fields, None) or (None, plain error)."""
    out: dict[str, Any] = {}
    name = str(data.get("name") or "").strip()
    if not name or len(name) > 120:
        return None, "Give the rule a name (up to 120 characters)."
    out["name"] = name
    types = data.get("event_types")
    if not isinstance(types, list) or not types or not all(isinstance(t, str) and t for t in types):
        return None, "Choose at least one kind of event."
    out["event_types"] = ["*"] if "*" in types else sorted(set(types))
    for key, model in (("camera_ids", Camera), ("zone_ids", Zone)):
        ids = data.get(key) or []
        if not isinstance(ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
            return None, f"{key} must be a list of numbers."
        if ids and model.query.filter(model.organization_id == org_id, model.id.in_(ids)).count() != len(set(ids)):
            return None, "One of the chosen cameras or zones is not in this shop."
        out[key] = sorted(set(ids))
    sev = data.get("min_severity", "medium")
    if sev not in SEVERITY_RANK:
        return None, "Minimum severity must be low, medium, high or critical."
    out["min_severity"] = sev
    sched = data.get("schedule") or {}
    if not isinstance(sched, dict):
        return None, "Schedule must be days and a start and end time."
    if sched:
        try:
            days = [int(d) for d in (sched.get("days") or [])]
            if any(d < 0 or d > 6 for d in days):
                raise ValueError
            start, end = sched.get("start", "00:00"), sched.get("end", "24:00")
            if not (0 <= _minutes(start) <= 1440 and 0 <= _minutes(end) <= 1440) or start == end:
                raise ValueError
        except (ValueError, TypeError):
            return None, "Schedule times must be HH:MM (start and end different) and days 0-6 (Monday = 0)."
        sched = {"days": sorted(set(days)), "start": start, "end": end}
    out["schedule_json"] = sched
    try:
        out["min_count"] = int(data.get("min_count", 1))
        out["window_minutes"] = int(data.get("window_minutes", 10))
        out["cooldown_seconds"] = int(data.get("cooldown_seconds", 300))
    except (TypeError, ValueError):
        return None, "Count, window and cool-down must be whole numbers."
    if not 1 <= out["min_count"] <= 1000 or not 1 <= out["window_minutes"] <= 1440:
        return None, "Count must be 1-1000 and the window 1-1440 minutes."
    if not 0 <= out["cooldown_seconds"] <= 86400:
        return None, "Cool-down must be 0 to 86400 seconds."
    fld, fmin = data.get("field") or None, data.get("field_min")
    if fld is not None:
        if fld not in field_ids(out["event_types"]):
            return None, "That measured value is not reported by the chosen kinds of event."
        try:
            fmin = float(fmin)
        except (TypeError, ValueError):
            return None, "Give a number for the measured value's threshold."
    out["field"], out["field_min"] = fld, (fmin if fld else None)
    ch_ids = data.get("channel_ids") or []
    if not isinstance(ch_ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in ch_ids):
        return None, "channel_ids must be a list of numbers."
    if ch_ids and AlertChannel.query.filter(AlertChannel.organization_id == org_id,
                                            AlertChannel.id.in_(ch_ids)).count() != len(set(ch_ids)):
        return None, "One of the chosen channels is not in this shop."
    out["channel_ids"] = sorted(set(ch_ids))
    out["send_in_quiet_hours"] = bool(data.get("send_in_quiet_hours", False))
    out["enabled"] = bool(data.get("enabled", True))
    return out, None


def ensure_default_rule(org_id: int) -> None:
    """A new shop starts with one rule that sends every alert at medium or above to every channel."""
    if AlertRule.query.filter_by(organization_id=org_id).first() is None:
        db.session.add(AlertRule(organization_id=org_id, name=DEFAULT_RULE_NAME, event_types=["*"], camera_ids=[],
                                 zone_ids=[], min_severity="medium", schedule_json={}, min_count=1,
                                 window_minutes=10, cooldown_seconds=0, channel_ids=[], is_default=True))
        db.session.flush()


# -- matching ---------------------------------------------------------------------------------------------------
def _number(value: Any) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def matches(rule: AlertRule, evt: Event) -> bool:
    """Everything except the schedule and the count window."""
    types = rule.event_types or []
    if "*" not in types and evt.type not in types:
        return False
    if rule.camera_ids and evt.camera_id not in rule.camera_ids:
        return False
    meta = evt.meta_json or {}
    if rule.zone_ids and meta.get("zone_id") not in rule.zone_ids:
        return False
    if SEVERITY_RANK.get(evt.severity, 2) < SEVERITY_RANK.get(rule.min_severity, 2):
        return False
    if rule.field:
        value = _number(meta.get(rule.field))
        if value is None or rule.field_min is None or value < rule.field_min:
            return False
    return True


def _count_in_window(rule: AlertRule, evt: Event) -> int:
    start = evt.occurred_at - timedelta(minutes=rule.window_minutes)
    q = Event.query.filter(Event.organization_id == evt.organization_id, Event.occurred_at >= start,
                           Event.occurred_at <= evt.occurred_at)
    if "*" not in (rule.event_types or []):
        q = q.filter(Event.type.in_(rule.event_types))
    if rule.camera_ids:
        q = q.filter(Event.camera_id.in_(rule.camera_ids))
    return sum(1 for e in q.limit(2000).all() if matches(rule, e))


def _usable_channels(org_id: int) -> list[AlertChannel]:
    cfg = current_app.config
    out = []
    for ch in AlertChannel.query.filter_by(organization_id=org_id, enabled=True).order_by(AlertChannel.id).all():
        c = ch.config_json or {}
        if ch.type == "telegram" and c.get("chat_id") and c.get("bot_token_encrypted"):
            out.append(ch)
        elif ch.type == "email" and c.get("to") and cfg.get("SMTP_HOST") and cfg.get("SMTP_FROM"):
            out.append(ch)
        elif ch.type == "web_push" and _subscriptions(c) and cfg.get("VAPID_PRIVATE_KEY"):
            out.append(ch)
    return out


def _subscriptions(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    subs = list(cfg.get("subscriptions") or [])
    if cfg.get("endpoint"):  # older single-subscription format
        subs.append({"endpoint": cfg["endpoint"], "keys": cfg.get("keys") or {}})
    return [s for s in subs if isinstance(s, dict) and s.get("endpoint")]


def evaluate_event(evt: Event, now: Optional[datetime] = None) -> list[AlertDelivery]:
    """Queue (or hold back, with the reason) the alerts this event triggers. Call after the event is flushed."""
    if evt.type in FLOW_TYPES:
        return []
    from backend.app import webhooks

    webhooks.enqueue(evt)  # Phase 11: every event that can alert also goes to the shop's webhook addresses
    now = now or utcnow()
    org = db.session.get(Organization, evt.organization_id)
    ensure_default_rule(evt.organization_id)
    zone = org_zone(org)
    local = to_local(evt.occurred_at, zone)
    usable = _usable_channels(evt.organization_id)
    quiet = in_quiet_hours(org, now)
    sev = SEVERITY_RANK.get(evt.severity, 2)
    rows: list[AlertDelivery] = []
    taken: dict[int, str] = {}  # channel id -> rule that already queued this event on it

    def record(rule: AlertRule, status: str, reason: Optional[str] = None,
               ch: Optional[AlertChannel] = None) -> None:
        row = AlertDelivery(organization_id=evt.organization_id, kind="alert", event_id=evt.id, rule_id=rule.id,
                            rule_name=rule.name, channel_id=ch.id if ch else None,
                            channel_type=ch.type if ch else None, status=status, reason=reason,
                            next_attempt_at=now if status == "pending" else None, created_at=now)
        db.session.add(row)
        rows.append(row)

    rules = AlertRule.query.filter_by(organization_id=evt.organization_id, enabled=True).order_by(
        AlertRule.is_default.asc(), AlertRule.id.asc()).all()  # the owner's own rules name the alert first
    for rule in rules:
        if not matches(rule, evt) or not schedule_allows(rule.schedule_json or {}, local):
            continue
        if rule.min_count > 1 and _count_in_window(rule, evt) < rule.min_count:
            continue
        if rule.cooldown_seconds:
            recent = (AlertDelivery.query.join(Event, AlertDelivery.event_id == Event.id)
                      .filter(AlertDelivery.rule_id == rule.id, AlertDelivery.kind == "alert",
                              AlertDelivery.status.in_(("pending", "sent")), Event.camera_id == evt.camera_id,
                              Event.type == evt.type,
                              AlertDelivery.created_at >= now - timedelta(seconds=rule.cooldown_seconds))
                      .first())
            if recent is not None:
                record(rule, "suppressed", "cooldown")
                continue
        if quiet and not rule.send_in_quiet_hours and not (org and org.quiet_hours_allow_high and sev >= 3):
            record(rule, "suppressed", "quiet_hours")
            continue
        targets = [c for c in usable if not rule.channel_ids or c.id in rule.channel_ids]
        if not targets:
            record(rule, "suppressed", "no_channel")
            continue
        for ch in targets:
            if sev < SEVERITY_RANK.get(ch.min_severity, 2):
                record(rule, "suppressed", "below_channel_minimum", ch)
            elif ch.id in taken:
                record(rule, "suppressed", "already_sent_by_rule", ch)
            else:
                taken[ch.id] = rule.name
                record(rule, "pending", None, ch)
    return rows


def queue_notice(org_id: int, text: str, kind: str = "notice", respect_quiet_hours: bool = True,
                 now: Optional[datetime] = None) -> list[AlertDelivery]:
    """A system notice or report on every usable channel."""
    now = now or utcnow()
    org = db.session.get(Organization, org_id)
    quiet = respect_quiet_hours and in_quiet_hours(org, now)
    rows = []
    for ch in _usable_channels(org_id):
        row = AlertDelivery(organization_id=org_id, kind=kind, channel_id=ch.id, channel_type=ch.type,
                            status="suppressed" if quiet else "pending", reason="quiet_hours" if quiet else None,
                            text=text, next_attempt_at=None if quiet else now, created_at=now)
        db.session.add(row)
        rows.append(row)
    return rows


# -- sending ----------------------------------------------------------------------------------------------------
def _read(key: Optional[str]) -> Optional[bytes]:
    if not key:
        return None
    storage = current_app.config.get("STORAGE")
    try:
        if storage is not None and storage.exists(key):
            return storage.read_media(key, current_app.config.get("FERNET_KEY", ""))
    except Exception:
        return None
    return None


def build_message(row: AlertDelivery) -> channels.Message:
    from backend.app.event_search import label_for  # avoids an import cycle at start-up

    base_url = str(current_app.config.get("PUBLIC_APP_URL") or "").rstrip("/")
    if row.kind != "alert" or row.event_id is None:
        title = "CamTrack report" if row.kind == "report" else "CamTrack"
        return channels.Message(title=title, body=row.text or "", url=base_url or None)
    evt = db.session.get(Event, row.event_id)
    org = db.session.get(Organization, row.organization_id)
    zone_tz = org_zone(org)
    local = to_local(evt.occurred_at, zone_tz)
    cam = evt.camera.name if evt.camera else f"Camera {evt.camera_id}"
    meta = evt.meta_json or {}
    zone_name = meta.get("zone_name")
    if not zone_name and isinstance(meta.get("zone_id"), int):
        z = db.session.get(Zone, meta["zone_id"])
        zone_name = z.name if z else None
    lines = [f"Camera: {cam}" + (f" · zone: {zone_name}" if zone_name else ""),
             f"When: {local.strftime('%d %b %Y, %H:%M:%S')} ({zone_tz.key})",
             f"Rule: {row.rule_name or 'deleted rule'}"]
    delay = (utcnow() - evt.occurred_at).total_seconds()
    if delay > LATE_NOTE_AFTER_S:
        lines.append(f"Sent {int(delay // 60)} min late: it reached CamTrack late (the shop PC may have been offline).")
    if meta.get("test") or evt.type == "test_alert":
        lines.append("This is a test, not a detection.")
    if meta.get("experimental") or evt.type.endswith("_experimental"):
        lines.append("Experimental check: please confirm on the clip.")
    clip_name = "clip.webm"
    if evt.clip_path and not evt.clip_path.removesuffix(".enc").endswith(".webm"):
        clip_name = "clip.mp4"
    return channels.Message(
        title=f"[{evt.severity.upper()}] {label_for(evt.type)}", body="\n".join(lines), severity=evt.severity,
        url=f"{base_url}/events?event={evt.id}" if base_url else None, snapshot=_read(evt.snapshot_path),
        clip=_read(evt.clip_path), clip_name=f"{clip_name[:-5]}_{evt.id}{clip_name[-5:]}", event_id=evt.id)


def _smtp_config() -> dict[str, Any]:
    c = current_app.config
    return {"host": c.get("SMTP_HOST"), "port": c.get("SMTP_PORT"), "username": c.get("SMTP_USERNAME"),
            "password": c.get("SMTP_PASSWORD"), "from": c.get("SMTP_FROM"), "security": c.get("SMTP_SECURITY")}


def send_row(row: AlertDelivery, msg: channels.Message) -> channels.SendResult:
    from edge_core.crypto import decrypt_secret

    ch = db.session.get(AlertChannel, row.channel_id) if row.channel_id else None
    if ch is None or not ch.enabled:
        return channels.SendResult(False, error="channel removed or turned off")
    cfg = ch.config_json or {}
    app_cfg = current_app.config
    if ch.type == "telegram":
        try:
            token = decrypt_secret(cfg.get("bot_token_encrypted") or "", app_cfg.get("FERNET_KEY", ""))
        except Exception:
            return channels.SendResult(False, error="Saved bot token cannot be read; save it again")
        return channels.send_telegram(app_cfg.get("TELEGRAM_API_BASE") or "https://api.telegram.org", token,
                                      str(cfg.get("chat_id")), msg)
    if ch.type == "email":
        return channels.send_email(_smtp_config(), list(cfg.get("to") or []), msg)
    if ch.type == "web_push":
        res = channels.send_web_push(app_cfg.get("VAPID_PRIVATE_KEY") or "", app_cfg.get("VAPID_SUBJECT") or "",
                                     _subscriptions(cfg), msg)
        if res.drop_subscriptions:
            keep = [s for s in _subscriptions(cfg) if s.get("endpoint") not in set(res.drop_subscriptions)]
            ch.config_json = {"subscriptions": keep}
        return res
    return channels.SendResult(False, error=f"unknown channel type {ch.type}")


def _stamp_event(evt: Event, accepted_at: datetime) -> None:
    """Phase 2 latency stamp on the event: when the first channel accepted it, and how many have."""
    meta = dict(evt.meta_json or {})
    latency = dict(meta.get("latency") or {}) if isinstance(meta.get("latency"), dict) else {}
    if "notified_at" not in latency:
        latency["notified_at"] = accepted_at.isoformat() + "Z"
        latency["notify_delay_s"] = round((accepted_at - evt.occurred_at).total_seconds(), 3)
    latency["channels_sent"] = int(latency.get("channels_sent") or 0) + 1
    evt.meta_json = {**meta, "latency": latency}


Sender = Callable[[AlertDelivery, channels.Message], channels.SendResult]


def dispatch_pending(limit: int = 50, now: Optional[datetime] = None, sender: Optional[Sender] = None) -> int:
    """Send due deliveries. Returns how many were attempted."""
    sender = sender or send_row
    now = now or utcnow()
    # a send cut off by a server restart is tried again (the channel may then get it twice; noted in DECISIONS.md)
    AlertDelivery.query.filter(AlertDelivery.status == "sending",
                               AlertDelivery.next_attempt_at < now - timedelta(minutes=STUCK_SENDING_MIN)).update(
        {"status": "pending", "next_attempt_at": now}, synchronize_session=False)
    due = (AlertDelivery.query.filter(AlertDelivery.status == "pending", AlertDelivery.next_attempt_at <= now)
           .order_by(AlertDelivery.next_attempt_at, AlertDelivery.id).limit(limit).all())
    for row in due:
        claimed = (AlertDelivery.query.filter_by(id=row.id, status="pending")
                   .update({"status": "sending", "next_attempt_at": utcnow()}, synchronize_session=False))
        db.session.commit()
        if not claimed:
            continue
        db.session.refresh(row)
        started = time.perf_counter()
        try:
            res = sender(row, build_message(row))
        except Exception as exc:  # a bug in one message must not stop the others
            logger.exception("Alert delivery %s failed", row.id)
            res = channels.SendResult(False, error=f"CamTrack error ({type(exc).__name__})")
        row.send_ms = channels.monotonic_ms(started)
        row.attempts += 1
        finished = utcnow()
        if res.ok:
            row.status, row.sent_at, row.provider_ref = "sent", finished, (res.ref or "")[:64]
            row.error = "; ".join(res.notes)[:255] or None
            base = row.created_at
            if row.kind == "alert" and row.event_id:
                evt = db.session.get(Event, row.event_id)
                if evt is not None:
                    base = evt.occurred_at
                    _stamp_event(evt, finished)
            row.latency_s = round((finished - base).total_seconds(), 3)
        else:
            row.error = (res.error or "not accepted")[:255]
            if res.retryable and row.attempts < MAX_ATTEMPTS:
                wait = res.retry_after or RETRY_DELAYS_S[min(row.attempts, len(RETRY_DELAYS_S)) - 1]
                row.status, row.next_attempt_at = "pending", finished + timedelta(seconds=float(wait))
            else:
                row.status = "failed"
        db.session.commit()
    return len(due)


def send_now(rows: list[AlertDelivery]) -> list[AlertDelivery]:
    """Send these at once (a test the owner is waiting for), then return them with their result."""
    db.session.commit()
    ids = [r.id for r in rows if r.status == "pending"]
    if ids:
        dispatch_ids(ids)
    return [db.session.get(AlertDelivery, r.id) for r in rows]


def dispatch_ids(ids: list[int], sender: Optional[Sender] = None) -> None:
    """Send these deliveries now, whatever else is queued (first attempt only; retries go via the worker)."""
    for row_id in ids:
        row = db.session.get(AlertDelivery, row_id)
        if row is not None and row.status == "pending":
            row.next_attempt_at = utcnow() - timedelta(days=3650)  # first in the queue
    db.session.commit()
    dispatch_pending(limit=len(ids), sender=sender)


# -- background worker ------------------------------------------------------------------------------------------
_wake = threading.Event()
_worker: Optional[threading.Thread] = None


def wake_worker() -> None:
    _wake.set()


def start_worker(app: Flask, every_s: float = 2.0) -> None:
    """One sender thread per server process (the server runs as one process; see DECISIONS.md)."""
    global _worker
    if _worker is not None and _worker.is_alive():
        return

    def loop() -> None:
        while True:
            _wake.wait(every_s)
            _wake.clear()
            try:
                with app.app_context():
                    alert_round()
            except Exception:
                logger.exception("Alert worker round failed")

    _worker = threading.Thread(target=loop, name="alert-worker", daemon=True)
    _worker.start()
    # Webhooks go to the shop's own servers, which may be slow or down: they get their own thread so they can never
    # hold up Telegram, email or push alerts.
    from backend.app import webhooks

    webhooks.start_worker(app, every_s=every_s)


def alert_round() -> None:
    """One pass of the alert sender: only alert channels, never webhooks."""
    while dispatch_pending() >= 50:
        pass


def local_day_bounds(day: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    """[start, end) of a local calendar day as naive UTC (handles days that are 23 or 25 hours long)."""
    start = datetime(day.year, day.month, day.day, tzinfo=zone)
    nxt = day + timedelta(days=1)
    end = datetime(nxt.year, nxt.month, nxt.day, tzinfo=zone)
    return (start.astimezone(timezone.utc).replace(tzinfo=None), end.astimezone(timezone.utc).replace(tzinfo=None))
