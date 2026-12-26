"""Phase 4 API: metric catalogue, alert rules, channels, the delivery log, per-rule results and period reports.

Everyone in the shop can read; only the owner and managers can change rules and channels.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import median
from typing import Any

from flask import Blueprint, Response, current_app, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required

from backend.app import alerts as alert_engine
from backend.app import metric_catalogue, rule_changes, webpush
from backend.app.extensions import db
from backend.app.models import AlertChannel, AlertDelivery, AlertRule, AuditLog, Camera, Event, Organization
from backend.app.reports import PERIOD_DAYS, period_report, report_csv

alerts_bp = Blueprint("alerts", __name__, url_prefix="/api")
EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
MAX_EMAIL_RECIPIENTS = 10
MAX_PUSH_SUBSCRIPTIONS = 20


def _org_id() -> int:
    return int(get_jwt()["org_id"])


def _can_edit() -> bool:
    return str(get_jwt().get("role") or "owner") in ("owner", "manager")


def _forbidden():
    return jsonify({"error": "Only the owner or a manager can change alerts"}), 403


def _audit(action: str, detail: str) -> None:
    db.session.add(AuditLog(organization_id=_org_id(), user_id=int(get_jwt_identity()), action=action,
                            detail=detail[:500]))


# -- catalogue --------------------------------------------------------------------------------------------------
@alerts_bp.get("/metrics/catalogue")
@jwt_required()
def get_catalogue():
    return jsonify({"metrics": metric_catalogue.catalogue()})


# -- rules ------------------------------------------------------------------------------------------------------
@alerts_bp.get("/alert-rules")
@jwt_required()
def list_rules():
    org_id = _org_id()
    alert_engine.ensure_default_rule(org_id)
    db.session.commit()
    rules = AlertRule.query.filter_by(organization_id=org_id).order_by(AlertRule.is_default.desc(), AlertRule.id).all()
    return jsonify({"rules": [r.to_dict() for r in rules]})


@alerts_bp.post("/alert-rules")
@jwt_required()
def create_rule():
    if not _can_edit():
        return _forbidden()
    org_id = _org_id()
    if AlertRule.query.filter_by(organization_id=org_id).count() >= 100:
        return jsonify({"error": "A shop can have up to 100 rules"}), 400
    fields, err = alert_engine.validate_rule(request.get_json(silent=True) or {}, org_id)
    if err:
        return jsonify({"error": err}), 400
    rule = AlertRule(organization_id=org_id, **fields)
    db.session.add(rule)
    db.session.flush()
    change = rule_changes.record(org_id, int(get_jwt_identity()), "create", rule, None)
    _audit("CREATE_ALERT_RULE", f"Created alert rule #{rule.id} '{rule.name}'")
    db.session.commit()
    return jsonify({"rule": rule.to_dict(), "change_id": change.id}), 201


@alerts_bp.put("/alert-rules/<int:rule_id>")
@jwt_required()
def update_rule(rule_id: int):
    if not _can_edit():
        return _forbidden()
    org_id = _org_id()
    rule = AlertRule.query.filter_by(id=rule_id, organization_id=org_id).first()
    if not rule:
        return jsonify({"error": "Rule not found"}), 404
    merged = {**rule.to_dict(), **(request.get_json(silent=True) or {})}
    fields, err = alert_engine.validate_rule(merged, org_id)
    if err:
        return jsonify({"error": err}), 400
    before = rule_changes.snapshot(rule)
    for key, value in fields.items():
        setattr(rule, key, value)
    db.session.flush()
    change = rule_changes.record(org_id, int(get_jwt_identity()), "update", rule, before)
    _audit("UPDATE_ALERT_RULE", f"Updated alert rule #{rule.id} '{rule.name}'")
    db.session.commit()
    return jsonify({"rule": rule.to_dict(), "change_id": change.id})


@alerts_bp.delete("/alert-rules/<int:rule_id>")
@jwt_required()
def delete_rule(rule_id: int):
    if not _can_edit():
        return _forbidden()
    rule = AlertRule.query.filter_by(id=rule_id, organization_id=_org_id()).first()
    if not rule:
        return jsonify({"error": "Rule not found"}), 404
    change = rule_changes.record(_org_id(), int(get_jwt_identity()), "delete", rule, rule_changes.snapshot(rule))
    _audit("DELETE_ALERT_RULE", f"Deleted alert rule #{rule.id} '{rule.name}'")
    db.session.delete(rule)  # its past deliveries keep the rule's name
    db.session.commit()
    return jsonify({"deleted": True, "change_id": change.id})


@alerts_bp.get("/alert-rules/baseline")
@jwt_required()
def get_rule_baselines():
    from backend.app import rule_metrics

    days = max(1, min(int(request.args.get("days", 7) or 7), 31))
    rows = rule_metrics.baselines(_org_id(), days=days)
    return jsonify({"rules": [{**r, "text": rule_metrics.trend_text(r)} for r in rows],
                    "min_baseline_days": rule_metrics.MIN_BASELINE_DAYS})


@alerts_bp.get("/alert-rules/organize")
@jwt_required()
def get_rule_organize():
    from backend.app.assistant.rule_draft import organize

    return jsonify(organize(_org_id()))


@alerts_bp.get("/alert-rules/changes")
@jwt_required()
def list_rule_changes():
    from backend.app.models import RuleChange

    limit = max(1, min(int(request.args.get("limit", 20) or 20), 100))
    rows = (RuleChange.query.filter_by(organization_id=_org_id()).order_by(RuleChange.id.desc()).limit(limit).all())
    return jsonify({"changes": [r.to_dict() for r in rows]})


@alerts_bp.post("/alert-rules/changes/<int:change_id>/undo")
@jwt_required()
def undo_rule_change(change_id: int):
    if not _can_edit():
        return _forbidden()
    reverse, err = rule_changes.undo(_org_id(), int(get_jwt_identity()), change_id)
    if err:
        db.session.rollback()
        return jsonify({"error": err}), 409
    db.session.commit()
    return jsonify({"undone": True, "change": reverse.to_dict()})


def rule_stats(org_id: int, days: int) -> list[dict[str, Any]]:
    """Per rule over the last `days` days: messages sent and held back (by reason), how the owner rated the
    alerted events, false alarms per camera per day, and the time from event to channel accepting it."""
    since = alert_engine.utcnow() - timedelta(days=days)
    rows = (AlertDelivery.query.filter(AlertDelivery.organization_id == org_id, AlertDelivery.kind == "alert",
                                       AlertDelivery.created_at >= since).all())
    events = {e.id: e for e in Event.query.filter(Event.id.in_({r.event_id for r in rows if r.event_id})).all()} \
        if rows else {}
    groups: dict[Any, list[AlertDelivery]] = defaultdict(list)
    for r in rows:
        groups[(r.rule_id, r.rule_name)].append(r)
    rules = {r.id: r for r in AlertRule.query.filter_by(organization_id=org_id).all()}
    for rid, rule in rules.items():
        groups.setdefault((rid, rule.name), [])
    out = []
    for (rid, name), items in groups.items():
        sent = [r for r in items if r.status == "sent"]
        alerted = {r.event_id for r in sent}
        ratings = Counter((events[e].feedback if e in events else None) or "unrated" for e in alerted)
        cams = {events[e].camera_id for e in alerted if e in events}
        false_by_cam = Counter(events[e].camera_id for e in alerted if e in events and events[e].feedback == "down")
        by_channel: dict[str, list[float]] = defaultdict(list)
        for r in sent:
            if r.latency_s is not None:
                by_channel[r.channel_type or "none"].append(r.latency_s)
        rated = ratings["up"] + ratings["down"]
        out.append({
            "rule_id": rid if rid in rules else None, "rule_name": name, "deleted": rid not in rules,
            "messages_sent": len(sent), "events_alerted": len(alerted),
            "failed": sum(1 for r in items if r.status == "failed"),
            "pending": sum(1 for r in items if r.status in ("pending", "sending")),
            "held_back": dict(Counter(r.reason or "unknown" for r in items if r.status == "suppressed")),
            "useful": ratings["up"], "false_alarm": ratings["down"], "unrated": ratings["unrated"],
            "useful_share": round(ratings["up"] / rated, 3) if rated else None,
            "false_alarms_per_camera_per_day": round(sum(false_by_cam.values()) / max(len(cams), 1) / days, 3),
            "worst_camera_false_alarms_per_day": round(max(false_by_cam.values()) / days, 3) if false_by_cam else 0.0,
            "latency_s": {ch: {"n": len(v), "median": round(median(v), 3), "max": round(max(v), 3)}
                          for ch, v in by_channel.items()},
        })
    out.sort(key=lambda s: (s["deleted"], -(s["messages_sent"])))
    return out


@alerts_bp.get("/alert-rules/stats")
@jwt_required()
def get_rule_stats():
    try:
        days = int(request.args.get("days", 7))
    except ValueError:
        return jsonify({"error": "days must be a whole number"}), 400
    if not 1 <= days <= 90:
        return jsonify({"error": "days must be 1-90"}), 400
    return jsonify({"days": days, "rules": rule_stats(_org_id(), days)})


# -- delivery log -----------------------------------------------------------------------------------------------
@alerts_bp.get("/events/<int:event_id>/deliveries")
@jwt_required()
def event_deliveries(event_id: int):
    evt = Event.query.filter_by(id=event_id, organization_id=_org_id()).first()
    if not evt:
        return jsonify({"error": "Event not found"}), 404
    rows = AlertDelivery.query.filter_by(event_id=evt.id).order_by(AlertDelivery.id).all()
    return jsonify({"deliveries": [r.to_dict() for r in rows]})


@alerts_bp.get("/alert-deliveries")
@jwt_required()
def list_deliveries():
    q = AlertDelivery.query.filter_by(organization_id=_org_id())
    status = request.args.get("status")
    if status:
        q = q.filter(AlertDelivery.status == status)
    try:
        limit = max(1, min(200, int(request.args.get("limit", 50))))
    except ValueError:
        return jsonify({"error": "limit must be a number"}), 400
    rows = q.order_by(AlertDelivery.id.desc()).limit(limit).all()
    return jsonify({"deliveries": [r.to_dict() for r in rows]})


# -- channels ---------------------------------------------------------------------------------------------------
def _channel_ready(ch: AlertChannel) -> dict[str, Any]:
    cfg, app_cfg = ch.config_json or {}, current_app.config
    if ch.type == "telegram":
        ok = bool(cfg.get("chat_id") and cfg.get("bot_token_encrypted"))
        return {"ready": ok, "why_not": None if ok else "Save the bot token and chat id"}
    if ch.type == "email":
        if not (app_cfg.get("SMTP_HOST") and app_cfg.get("SMTP_FROM")):
            return {"ready": False, "why_not": "Email sending is not set up on this server yet"}
        return {"ready": bool(cfg.get("to")), "why_not": None if cfg.get("to") else "Add at least one address"}
    if ch.type == "web_push":
        if not app_cfg.get("VAPID_PRIVATE_KEY"):
            return {"ready": False, "why_not": "Browser alerts are not set up on this server yet"}
        n = len(alert_engine._subscriptions(cfg))
        return {"ready": n > 0, "why_not": None if n else "Turn on alerts in a browser"}
    return {"ready": False, "why_not": "Unknown channel"}


@alerts_bp.get("/alert-channels")
@jwt_required()
def list_channels():
    chans = AlertChannel.query.filter_by(organization_id=_org_id()).order_by(AlertChannel.id).all()
    cfg = current_app.config
    return jsonify({
        "channels": [{**c.to_dict(), **_channel_ready(c)} for c in chans],
        "server": {"email": bool(cfg.get("SMTP_HOST") and cfg.get("SMTP_FROM")),
                   "web_push": bool(cfg.get("VAPID_PRIVATE_KEY") and cfg.get("VAPID_SUBJECT")),
                   "telegram": True, "whatsapp": False,
                   "whatsapp_note": "Needs a verified Meta Business account; not available yet."},
    })


@alerts_bp.put("/alert-channels/email")
@jwt_required()
def save_email_channel():
    if not _can_edit():
        return _forbidden()
    org_id = _org_id()
    body = request.get_json(silent=True) or {}
    raw = body.get("to") or []
    if isinstance(raw, str):
        raw = re.split(r"[,;\s]+", raw)
    to = sorted({str(a).strip().lower() for a in raw if str(a).strip()})
    bad = [a for a in to if not EMAIL_RE.match(a) or len(a) > 254]
    if bad:
        return jsonify({"error": f"Not an email address: {bad[0]}"}), 400
    if len(to) > MAX_EMAIL_RECIPIENTS:
        return jsonify({"error": f"Up to {MAX_EMAIL_RECIPIENTS} addresses"}), 400
    sev = body.get("min_severity", "medium")
    if sev not in alert_engine.SEVERITY_RANK:
        return jsonify({"error": "min_severity must be low, medium, high or critical"}), 400
    ch = AlertChannel.query.filter_by(organization_id=org_id, type="email").first()
    if ch is None:
        ch = AlertChannel(organization_id=org_id, type="email", config_json={})
        db.session.add(ch)
    ch.config_json = {"to": to}
    ch.min_severity = sev
    ch.enabled = bool(body.get("enabled", True)) and bool(to)
    _audit("UPDATE_EMAIL_ALERTS", f"Email alerts to {len(to)} address(es)")
    db.session.commit()
    return jsonify({"channel": {**ch.to_dict(), **_channel_ready(ch)}})


@alerts_bp.post("/alert-channels/<int:channel_id>/test")
@jwt_required()
def test_channel(channel_id: int):
    if not _can_edit():
        return _forbidden()
    org_id = _org_id()
    ch = AlertChannel.query.filter_by(id=channel_id, organization_id=org_id).first()
    if not ch:
        return jsonify({"error": "Channel not found"}), 404
    if not ch.enabled or not _channel_ready(ch)["ready"]:
        return jsonify({"error": _channel_ready(ch)["why_not"] or "Channel is turned off"}), 400
    row = AlertDelivery(organization_id=org_id, kind="test", channel_id=ch.id, channel_type=ch.type,
                        status="pending", text="Test message from CamTrack Settings. Alerts will arrive like this.",
                        next_attempt_at=alert_engine.utcnow(), created_at=alert_engine.utcnow())
    db.session.add(row)
    result = alert_engine.send_now([row])[0]
    return jsonify({"delivery": result.to_dict(), "sent": result.status == "sent"}), \
        200 if result.status == "sent" else 502


@alerts_bp.post("/alert-channels/telegram/find-chat")
@jwt_required()
def find_telegram_chat():
    """Help the owner find their chat id: after they send any message to their bot, read the bot's recent updates
    (Bot API getUpdates) with the saved token and list the chats that wrote to it."""
    import json as _json
    from urllib import error as urlerror
    from urllib import request as urlrequest

    from edge_core.crypto import decrypt_secret

    if not _can_edit():
        return _forbidden()
    ch = AlertChannel.query.filter_by(organization_id=_org_id(), type="telegram").first()
    enc = (ch.config_json or {}).get("bot_token_encrypted") if ch else None
    if not enc:
        return jsonify({"error": "Save the bot token first"}), 400
    try:
        token = decrypt_secret(enc, current_app.config["FERNET_KEY"])
    except Exception:
        return jsonify({"error": "Saved bot token cannot be read; save it again"}), 400
    base = (current_app.config.get("TELEGRAM_API_BASE") or "https://api.telegram.org").rstrip("/")
    try:
        with urlrequest.urlopen(f"{base}/bot{token}/getUpdates?timeout=0&limit=100", timeout=10) as resp:
            payload = _json.loads(resp.read().decode("utf-8") or "{}")
    except urlerror.HTTPError as exc:
        desc = ""
        try:
            desc = _json.loads(exc.read().decode("utf-8") or "{}").get("description") or ""
        except (ValueError, OSError):
            pass
        return jsonify({"error": f"Telegram {exc.code}: {desc[:150] or 'refused'}"}), 502
    except (urlerror.URLError, TimeoutError, OSError, ValueError) as exc:
        return jsonify({"error": f"Telegram unreachable ({type(exc).__name__})"}), 502
    chats: dict[str, dict[str, Any]] = {}
    for upd in payload.get("result") or []:
        for key in ("message", "channel_post", "my_chat_member", "edited_message"):
            chat = (upd.get(key) or {}).get("chat")
            if isinstance(chat, dict) and chat.get("id") is not None:
                name = chat.get("title") or " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) \
                    or chat.get("username") or str(chat["id"])
                chats[str(chat["id"])] = {"chat_id": str(chat["id"]), "name": name[:80], "type": chat.get("type")}
    if not chats:
        return jsonify({"chats": [], "hint": "No messages yet. Open your bot in Telegram, press Start or send it "
                                             "any message, then try again."})
    return jsonify({"chats": list(chats.values())})


@alerts_bp.get("/push/public-key")
@jwt_required()
def push_public_key():
    key = current_app.config.get("VAPID_PRIVATE_KEY") or ""
    if not key or not current_app.config.get("VAPID_SUBJECT"):
        return jsonify({"error": "Browser alerts are not set up on this server", "reason_code": "NO_VAPID"}), 503
    return jsonify({"public_key": webpush.vapid_public_key(key)})


@alerts_bp.post("/push/subscriptions")
@jwt_required()
def add_push_subscription():
    """Add this browser to the shop's browser-alert channel (several browsers and phones can be added)."""
    org_id = _org_id()
    body = request.get_json(silent=True) or {}
    endpoint = str(body.get("endpoint") or "").strip()
    keys = body.get("keys") if isinstance(body.get("keys"), dict) else {}
    if not endpoint.startswith("https://") or len(endpoint) > 1000:
        return jsonify({"error": "Valid HTTPS push endpoint required"}), 400
    try:
        if len(webpush.b64url_decode(str(keys.get("p256dh") or ""))) != 65 or \
                len(webpush.b64url_decode(str(keys.get("auth") or ""))) != 16:
            raise ValueError
    except ValueError:
        return jsonify({"error": "The browser's subscription keys are missing or malformed"}), 400
    ch = AlertChannel.query.filter_by(organization_id=org_id, type="web_push").first()
    if ch is None:
        ch = AlertChannel(organization_id=org_id, type="web_push", config_json={})
        db.session.add(ch)
    subs = [s for s in alert_engine._subscriptions(ch.config_json or {}) if s.get("endpoint") != endpoint]
    subs.append({"endpoint": endpoint, "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]},
                 "user_id": int(get_jwt_identity())})
    ch.config_json = {"subscriptions": subs[-MAX_PUSH_SUBSCRIPTIONS:]}
    ch.enabled = True
    _audit("SUBSCRIBE_WEB_PUSH", "Added a browser for alerts")
    db.session.commit()
    return jsonify({"channel": {**ch.to_dict(), **_channel_ready(ch)}}), 201


@alerts_bp.delete("/push/subscriptions")
@jwt_required()
def remove_push_subscription():
    org_id = _org_id()
    endpoint = str((request.get_json(silent=True) or {}).get("endpoint") or "").strip()
    ch = AlertChannel.query.filter_by(organization_id=org_id, type="web_push").first()
    if ch is not None:
        subs = [s for s in alert_engine._subscriptions(ch.config_json or {}) if s.get("endpoint") != endpoint]
        ch.config_json = {"subscriptions": subs}
        ch.enabled = bool(subs) and ch.enabled
        _audit("UNSUBSCRIBE_WEB_PUSH", "Removed a browser from alerts")
        db.session.commit()
    return jsonify({"removed": True})


# -- reports ----------------------------------------------------------------------------------------------------
@alerts_bp.get("/reports/period")
@jwt_required()
def get_period_report():
    org_id = _org_id()
    period = request.args.get("period", "day")
    if period not in PERIOD_DAYS:
        return jsonify({"error": "period must be day or week"}), 400
    raw = request.args.get("date")
    org = db.session.get(Organization, org_id)
    if raw:
        try:
            day = date.fromisoformat(raw)
        except ValueError:
            return jsonify({"error": "date must be YYYY-MM-DD"}), 400
    else:
        day = alert_engine.to_local(alert_engine.utcnow(), alert_engine.org_zone(org)).date()
    rep = period_report(org_id, period, day)
    if request.args.get("format") == "csv":
        name = f"camtrack_{period}_{rep['first_day']}.csv"
        return Response(report_csv(org_id, rep), mimetype="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})
    return jsonify({"report": rep})


@alerts_bp.get("/cameras/<int:camera_id>/alert-summary")
@jwt_required()
def camera_alert_summary(camera_id: int):
    """Alerts sent for one camera in the last 7 days (used on the camera page)."""
    org_id = _org_id()
    cam = Camera.query.filter_by(id=camera_id, organization_id=org_id).first()
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    since = alert_engine.utcnow() - timedelta(days=7)
    rows = (AlertDelivery.query.join(Event, AlertDelivery.event_id == Event.id)
            .filter(Event.camera_id == cam.id, AlertDelivery.created_at >= since).all())
    return jsonify({"sent": sum(1 for r in rows if r.status == "sent"),
                    "held_back": dict(Counter(r.reason for r in rows if r.status == "suppressed"))})
