"""Phase 11: the public read-only API (``/api/v1``) and the owner's page for keys and webhooks (``/api/integrations``).

Keys look like ``ctk_<8 hex>_<secret>``; only the prefix and a SHA-256 of the whole key are stored, so a lost key
cannot be shown again, only revoked. Each key has scopes (events:read, cameras:read, reports:read). The API never
returns camera addresses or passwords, number plates, or footage; it is read-only. Keys and webhooks are managed by
the owner only and every change is audit-logged.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import date, datetime, timezone
from functools import wraps
from typing import Any, Callable, Optional

from flask import Blueprint, current_app, g, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required
from sqlalchemy import func

from backend.app.alerts import local_day_bounds, org_zone
from backend.app.event_search import label_for
from backend.app.extensions import db
from backend.app.models import (ApiKey, AuditLog, Camera, Event, Organization, Site, WebhookDelivery,
                                WebhookEndpoint, utcnow)
from backend.app.search_vehicle_routes import PLATE_META
from backend.app.vehicles import PLATE_KEYS

v1_bp = Blueprint("public_api_v1", __name__, url_prefix="/api/v1")
integrations_bp = Blueprint("integrations", __name__, url_prefix="/api/integrations")

SCOPES = {
    "events:read": "Read events (what happened, when, which camera)",
    "cameras:read": "Read branches and cameras (names and online status; never addresses or passwords)",
    "reports:read": "Read daily counts",
}
HIDDEN_META = set(PLATE_META) | set(PLATE_KEYS) | {"snapshot_path", "clip_path", "crop_path", "face_boxes"}
RATE_LIMIT_PER_MIN = 120
MAX_KEYS = 20
MAX_WEBHOOKS = 10
_hits: dict[str, list[float]] = {}  # by key prefix (unique), not row id


# --- shared shapes -------------------------------------------------------------------------------------------

def public_event(evt: Event) -> dict[str, Any]:
    cam = evt.camera
    site = cam.site if cam else None
    meta = {k: v for k, v in (evt.meta_json or {}).items() if k not in HIDDEN_META and not str(k).startswith("_")}
    return {
        "id": evt.id,
        "type": evt.type,
        "label": label_for(evt.type),
        "severity": evt.severity,
        "occurred_at": evt.occurred_at.isoformat() + "Z",
        "camera": {"id": cam.id, "name": cam.name} if cam else None,
        "site": {"id": site.id, "name": site.name} if site else None,
        "has_photo": bool(evt.snapshot_path),
        "has_clip": bool(evt.clip_path),
        "app_path": f"/events?event={evt.id}",
        "details": meta,
    }


def public_camera(cam: Camera) -> dict[str, Any]:
    return {"id": cam.id, "site_id": cam.site_id, "name": cam.name, "status": cam.status,
            "last_seen_at": cam.last_seen_at.isoformat() + "Z" if cam.last_seen_at else None,
            "health": cam.health_state}


# --- keys --------------------------------------------------------------------------------------------------------

def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def create_key(org_id: int, user_id: Optional[int], name: str, scopes: list[str]) -> tuple[ApiKey, str]:
    prefix = "ctk_" + secrets.token_hex(4)
    while ApiKey.query.filter_by(prefix=prefix).first() is not None:
        prefix = "ctk_" + secrets.token_hex(4)
    key = f"{prefix}_{secrets.token_urlsafe(32)}"
    row = ApiKey(organization_id=org_id, name=name, prefix=prefix, key_hash=_hash(key),
                 scopes=sorted(set(scopes)), created_by_user_id=user_id)
    db.session.add(row)
    return row, key


def _key_from_request() -> Optional[ApiKey]:
    auth = request.headers.get("Authorization", "")
    key = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not key.startswith("ctk_") or key.count("_") < 2:
        return None
    prefix = "_".join(key.split("_", 2)[:2])
    row = ApiKey.query.filter_by(prefix=prefix).first()
    if row is None or row.revoked_at is not None or not hmac.compare_digest(row.key_hash, _hash(key)):
        return None
    return row


def api_key_required(scope: str) -> Callable:
    def deco(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any):
            row = _key_from_request()
            if row is None:
                return jsonify({"error": "A valid API key is required: Authorization: Bearer ctk_...",
                                "reason_code": "BAD_API_KEY"}), 401
            if scope not in (row.scopes or []):
                return jsonify({"error": f"This key does not have the '{scope}' scope.",
                                "reason_code": "MISSING_SCOPE"}), 403
            now = time.time()
            hits = [t for t in _hits.get(row.prefix, []) if now - t < 60]
            limit = int(current_app.config.get("PUBLIC_API_RATE_PER_MIN", RATE_LIMIT_PER_MIN))
            if len(hits) >= limit:
                resp = jsonify({"error": f"At most {limit} requests a minute per key.", "reason_code": "RATE_LIMITED"})
                resp.headers["Retry-After"] = str(int(60 - (now - hits[0])) + 1)
                return resp, 429
            hits.append(now)
            _hits[row.prefix] = hits
            if row.last_used_at is None or (utcnow() - row.last_used_at).total_seconds() > 60:
                row.last_used_at = utcnow()
                db.session.commit()
            g.api_key = row
            g.org_id = row.organization_id
            return fn(*args, **kwargs)

        return wrapper

    return deco


def _int_arg(name: str, default: Optional[int] = None, lo: int = 0, hi: int = 2**31) -> Optional[int]:
    raw = request.args.get(name)
    if raw in (None, ""):
        return default
    value = int(raw)  # ValueError -> 400 below
    if not lo <= value <= hi:
        raise ValueError(name)
    return value


def _iso_arg(name: str) -> Optional[datetime]:
    raw = request.args.get(name)
    if not raw:
        return None
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


# --- /api/v1 -----------------------------------------------------------------------------------------------------

@v1_bp.get("/sites")
@api_key_required("cameras:read")
def v1_sites():
    sites = Site.query.filter_by(organization_id=g.org_id).order_by(Site.id.asc()).all()
    return jsonify({"sites": [{"id": s.id, "name": s.name, "timezone": s.timezone} for s in sites]})


@v1_bp.get("/cameras")
@api_key_required("cameras:read")
def v1_cameras():
    q = Camera.query.filter_by(organization_id=g.org_id)
    try:
        site_id = _int_arg("site_id", lo=1)
    except ValueError:
        return jsonify({"error": "site_id must be a number"}), 400
    if site_id:
        q = q.filter_by(site_id=site_id)
    return jsonify({"cameras": [public_camera(c) for c in q.order_by(Camera.id.asc()).all()]})


@v1_bp.get("/events")
@api_key_required("events:read")
def v1_events():
    """Events in id order. Poll with ``since_id`` = the last ``next_since_id`` to get only new ones."""
    try:
        since_id = _int_arg("since_id", 0)
        limit = _int_arg("limit", 100, 1, 500)
        camera_id = _int_arg("camera_id", lo=1)
        site_id = _int_arg("site_id", lo=1)
        start, end = _iso_arg("start"), _iso_arg("end")
    except ValueError:
        return jsonify({"error": "since_id, limit (1-500), camera_id and site_id are numbers; start and end are "
                                 "ISO 8601 times"}), 400
    q = Event.query.filter(Event.organization_id == g.org_id, Event.id > since_id)
    if camera_id:
        q = q.filter(Event.camera_id == camera_id)
    if site_id:
        q = q.join(Camera, Camera.id == Event.camera_id).filter(Camera.site_id == site_id)
    if start:
        q = q.filter(Event.occurred_at >= start)
    if end:
        q = q.filter(Event.occurred_at < end)
    types = [t for t in (request.args.get("type") or "").split(",") if t]
    if types:
        q = q.filter(Event.type.in_(types))
    rows = q.order_by(Event.id.asc()).limit(limit + 1).all()
    more = len(rows) > limit
    rows = rows[:limit]
    return jsonify({"events": [public_event(e) for e in rows],
                    "next_since_id": rows[-1].id if rows else since_id, "has_more": more})


@v1_bp.get("/reports/daily")
@api_key_required("reports:read")
def v1_daily():
    """Counts for one local calendar day in the shop's time zone, straight from the event log."""
    try:
        day = date.fromisoformat(request.args.get("date") or "")
        site_id = _int_arg("site_id", lo=1)
    except ValueError:
        return jsonify({"error": "date (YYYY-MM-DD) is required; site_id is a number"}), 400
    org = db.session.get(Organization, g.org_id)
    zone = org_zone(org)
    start, end = local_day_bounds(day, zone)
    q = (db.session.query(Event.type, Event.severity, func.count(Event.id))
         .join(Camera, Camera.id == Event.camera_id)
         .filter(Event.organization_id == g.org_id, Event.occurred_at >= start, Event.occurred_at < end))
    if site_id:
        q = q.filter(Camera.site_id == site_id)
    by_type: dict[str, int] = {}
    by_sev: dict[str, int] = {}
    total = 0
    for kind, sev, n in q.group_by(Event.type, Event.severity).all():
        by_type[kind] = by_type.get(kind, 0) + n
        by_sev[sev] = by_sev.get(sev, 0) + n
        total += n
    return jsonify({"date": day.isoformat(), "timezone": str(zone), "site_id": site_id,
                    "window_utc": {"start": start.isoformat() + "Z", "end": end.isoformat() + "Z"},
                    "events_total": total, "by_type": dict(sorted(by_type.items())),
                    "by_severity": dict(sorted(by_sev.items())),
                    "source": "Counted from the event log for that day; nothing is estimated."})


# --- /api/integrations (owner) --------------------------------------------------------------------------------

def _owner_only():
    if str(get_jwt().get("role") or "") != "owner":
        return jsonify({"error": "Only the owner can manage API keys and webhooks."}), 403
    return None


def _org() -> int:
    return int(get_jwt()["org_id"])


def _uid() -> Optional[int]:
    try:
        return int(get_jwt_identity())
    except (TypeError, ValueError):
        return None


def _audit(action: str, detail: str) -> None:
    db.session.add(AuditLog(organization_id=_org(), user_id=_uid(), action=action, detail=detail[:500]))


@integrations_bp.get("")
@jwt_required()
def integrations_overview():
    if (denied := _owner_only()) is not None:
        return denied
    org_id = _org()
    keys = ApiKey.query.filter_by(organization_id=org_id).order_by(ApiKey.created_at.desc()).all()
    hooks = WebhookEndpoint.query.filter_by(organization_id=org_id).order_by(WebhookEndpoint.created_at.desc()).all()
    recent = (WebhookDelivery.query.filter_by(organization_id=org_id)
              .order_by(WebhookDelivery.created_at.desc()).limit(30).all())
    return jsonify({"keys": [k.to_dict() for k in keys], "webhooks": [h.to_dict() for h in hooks],
                    "deliveries": [d.to_dict() for d in recent], "scopes": SCOPES,
                    "docs_path": "docs/API.md"})


@integrations_bp.post("/keys")
@jwt_required()
def integrations_create_key():
    if (denied := _owner_only()) is not None:
        return denied
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()[:80]
    scopes = data.get("scopes") or []
    if not name:
        return jsonify({"error": "Give the key a name, such as the app that will use it."}), 400
    if not isinstance(scopes, list) or not scopes or any(s not in SCOPES for s in scopes):
        return jsonify({"error": f"Choose at least one scope: {', '.join(SCOPES)}"}), 400
    if ApiKey.query.filter_by(organization_id=_org(), revoked_at=None).count() >= MAX_KEYS:
        return jsonify({"error": f"At most {MAX_KEYS} active keys. Revoke one first."}), 409
    row, key = create_key(_org(), _uid(), name, scopes)
    db.session.flush()
    _audit("API_KEY_CREATE", f"Created API key {row.prefix} '{name}' with {', '.join(row.scopes)}")
    db.session.commit()
    return jsonify({"key": row.to_dict(), "secret": key,
                    "note": "Copy this key now. CamTrack keeps only a fingerprint and cannot show it again."}), 201


@integrations_bp.delete("/keys/<int:key_id>")
@jwt_required()
def integrations_revoke_key(key_id: int):
    if (denied := _owner_only()) is not None:
        return denied
    row = ApiKey.query.filter_by(id=key_id, organization_id=_org()).first()
    if row is None:
        return jsonify({"error": "Key not found"}), 404
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        _audit("API_KEY_REVOKE", f"Revoked API key {row.prefix} '{row.name}'")
        db.session.commit()
    return jsonify({"key": row.to_dict()})


@integrations_bp.post("/webhooks")
@jwt_required()
def integrations_create_webhook():
    from backend.app import webhooks
    from backend.app.event_search import EVENT_LABELS

    if (denied := _owner_only()) is not None:
        return denied
    data = request.get_json(silent=True) or {}
    types = data.get("event_types") or []
    sev = str(data.get("min_severity") or "low")
    if not isinstance(types, list) or any(t not in EVENT_LABELS for t in types):
        return jsonify({"error": "Unknown event type in event_types."}), 400
    if sev not in webhooks.SEVERITY_RANK:
        return jsonify({"error": "min_severity must be low, medium, high or critical."}), 400
    if WebhookEndpoint.query.filter_by(organization_id=_org()).count() >= MAX_WEBHOOKS:
        return jsonify({"error": f"At most {MAX_WEBHOOKS} webhook addresses."}), 409
    try:
        ep, secret = webhooks.create_endpoint(_org(), _uid(), str(data.get("url") or ""), types, sev)
    except webhooks.UnsafeAddress as exc:
        return jsonify({"error": str(exc), "reason_code": "UNSAFE_WEBHOOK_URL"}), 400
    db.session.flush()
    _audit("WEBHOOK_CREATE", f"Added webhook {ep.id} to {ep.url}")
    db.session.commit()
    return jsonify({"webhook": ep.to_dict(), "secret": secret,
                    "note": "Copy the signing secret now; it is needed to check that messages come from CamTrack. "
                            "It cannot be shown again."}), 201


@integrations_bp.delete("/webhooks/<int:hook_id>")
@jwt_required()
def integrations_delete_webhook(hook_id: int):
    if (denied := _owner_only()) is not None:
        return denied
    ep = WebhookEndpoint.query.filter_by(id=hook_id, organization_id=_org()).first()
    if ep is None:
        return jsonify({"error": "Webhook not found"}), 404
    _audit("WEBHOOK_DELETE", f"Removed webhook {ep.id} ({ep.url})")
    db.session.delete(ep)
    db.session.commit()
    return jsonify({"deleted": True})


@integrations_bp.post("/webhooks/<int:hook_id>/test")
@jwt_required()
def integrations_test_webhook(hook_id: int):
    from backend.app import webhooks

    if (denied := _owner_only()) is not None:
        return denied
    ep = WebhookEndpoint.query.filter_by(id=hook_id, organization_id=_org()).first()
    if ep is None:
        return jsonify({"error": "Webhook not found"}), 404
    row = WebhookDelivery(organization_id=ep.organization_id, endpoint_id=ep.id, kind="test",
                          next_attempt_at=utcnow())
    db.session.add(row)
    db.session.flush()
    webhooks.attempt(row)
    if row.status == "pending":  # a test is tried once; it is not retried in the background
        row.status, row.next_attempt_at = "failed", None
    db.session.commit()
    return jsonify({"delivery": row.to_dict()})
