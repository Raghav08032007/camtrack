"""Billing on Razorpay Subscriptions (Phase 12).

Facts used here come from Razorpay's official docs (checked 2026-12-25; see docs/BILLING.md):
- POST /v1/subscriptions {plan_id, total_count, quantity, customer_notify, notes} returns a ``sub_...`` entity with a
  status (created, authenticated, active, pending, halted, cancelled, completed, expired, paused).
- POST /v1/subscriptions/:id/cancel {cancel_at_cycle_end: 1} cancels at the end of the paid cycle.
- API auth is HTTP Basic key_id:key_secret.
- Checkout's success handler returns razorpay_payment_id, razorpay_subscription_id and razorpay_signature, where the
  signature is HMAC-SHA256(payment_id + "|" + subscription_id, key_secret). We use OUR stored subscription id.
- Webhooks carry X-Razorpay-Signature = HMAC-SHA256(raw body, webhook secret) and x-razorpay-event-id; they are
  retried for 24 hours and may arrive twice or out of order. The entity is at payload.subscription.entity.

Prices are never written in code. Plans come from the BILLING_PLANS setting (JSON), which the owner fills in after
creating the plans in their Razorpay dashboard; with none set, every screen says "Prices not set yet".
BILLING_ENFORCE (off by default) decides whether the camera count is limited by what is paid for.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from typing import Any, Optional
from urllib import error as urlerror
from urllib import request as urlrequest

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError

from backend.app.extensions import db
from backend.app.models import AuditLog, BillingEvent, Camera, Subscription

subscriptions_bp = Blueprint("subscriptions", __name__, url_prefix="/api/billing")

PAID_STATUSES = ("authenticated", "active", "pending")  # pending: a charge failed and Razorpay is retrying
FINAL_STATUSES = ("cancelled", "completed", "expired")
KNOWN_STATUSES = ("created", "authenticated", "active", "pending", "halted", "cancelled", "completed", "expired",
                  "paused")
API_BASE = "https://api.razorpay.com"


class BillingNotReady(Exception):
    pass


# -- settings ----------------------------------------------------------------------------------------------------
def _setting(name: str, default: str = "") -> str:
    value = current_app.config.get(name)
    return str(value if value is not None else os.getenv(name, default))


def plans() -> list[dict[str, Any]]:
    """The owner's plans from BILLING_PLANS. Each needs key, name, razorpay_plan_id, inr_per_camera (what that
    Razorpay plan charges per unit per period), period and total_count. Malformed entries are skipped."""
    raw = current_app.config.get("BILLING_PLANS")
    if raw is None:
        raw = os.getenv("BILLING_PLANS", "")
    if isinstance(raw, str) and not raw.strip():
        return []
    try:
        items = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        current_app.logger.warning("BILLING_PLANS is not valid JSON; no plans shown")
        return []
    out = []
    for p in items or []:
        try:
            plan = {"key": str(p["key"]), "name": str(p["name"]), "razorpay_plan_id": str(p["razorpay_plan_id"]),
                    "inr_per_camera": float(p["inr_per_camera"]), "period": str(p["period"]),
                    "total_count": int(p["total_count"]), "notes": str(p.get("notes") or "")}
        except (KeyError, TypeError, ValueError):
            current_app.logger.warning("BILLING_PLANS entry skipped: needs key, name, razorpay_plan_id, "
                                       "inr_per_camera, period, total_count")
            continue
        if plan["inr_per_camera"] > 0 and plan["total_count"] > 0 and plan["razorpay_plan_id"].startswith("plan_"):
            out.append(plan)
    return out


def public_plans() -> dict[str, Any]:
    items = [{k: v for k, v in p.items() if k != "razorpay_plan_id"} for p in plans()]
    return {"prices_set": bool(items), "plans": items, "currency": "INR", "per": "camera",
            "detail": None if items else "Prices not set yet. Ask CamTrack for a quote.",
            "test_mode": _setting("RAZORPAY_KEY_ID").startswith("rzp_test_")}


def enforcing() -> bool:
    return _setting("BILLING_ENFORCE", "false").lower() == "true"


def current_subscription(org_id: int) -> Optional[Subscription]:
    return (Subscription.query.filter_by(organization_id=org_id)
            .order_by(Subscription.created_at.desc(), Subscription.id.desc()).first())


def camera_limit(org_id: int) -> Optional[int]:
    """None = no limit (billing not enforced). Otherwise cameras paid for, or BILLING_FREE_CAMERAS without a plan."""
    if not enforcing():
        return None
    sub = current_subscription(org_id)
    if sub and sub.status in PAID_STATUSES:
        return int(sub.quantity)
    try:
        return max(0, int(_setting("BILLING_FREE_CAMERAS", "0")))
    except ValueError:
        return 0


def limit_reached(org_id: int, adding: int = 1) -> Optional[dict[str, Any]]:
    """The refusal body when adding cameras would pass what is paid for; None when allowed."""
    limit = camera_limit(org_id)
    if limit is None:
        return None
    have = Camera.query.filter_by(organization_id=org_id).count()
    if have + adding <= limit:
        return None
    return {"error": f"Your plan covers {limit} camera(s) and you have {have}. Add cameras to your plan in "
                     "Settings → Plan and billing.", "reason_code": "PLAN_CAMERA_LIMIT", "limit": limit, "cameras": have}


# -- Razorpay API ------------------------------------------------------------------------------------------------
def _keys() -> tuple[str, str]:
    key_id, secret = _setting("RAZORPAY_KEY_ID"), _setting("RAZORPAY_KEY_SECRET")
    if not key_id or not secret:
        raise BillingNotReady("Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in .env (test keys start with rzp_test_).")
    return key_id, secret


def razorpay(method: str, path: str, body: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    key_id, secret = _keys()
    base = _setting("RAZORPAY_API_BASE", API_BASE).rstrip("/")
    auth = base64.b64encode(f"{key_id}:{secret}".encode()).decode("ascii")
    req = urlrequest.Request(base + path, method=method,
                             data=json.dumps(body).encode() if body is not None else None,
                             headers={"Content-Type": "application/json", "Authorization": f"Basic {auth}"})
    try:
        with urlrequest.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urlerror.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8")).get("error", {}).get("description")
        except Exception:
            detail = None
        raise RuntimeError(f"Razorpay said no (HTTP {exc.code}): {detail or 'no detail'}") from None
    except (urlerror.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Could not reach Razorpay: {type(exc).__name__}") from None


def _ts(value: Any) -> Optional[datetime]:
    try:
        return datetime.fromtimestamp(int(value), timezone.utc).replace(tzinfo=None) if value else None
    except (TypeError, ValueError, OSError):
        return None


def _apply_entity(sub: Subscription, entity: dict[str, Any]) -> None:
    status = str(entity.get("status") or "")
    if status in KNOWN_STATUSES and not (sub.status in FINAL_STATUSES and status not in FINAL_STATUSES):
        sub.status = status  # a finished subscription never comes back from a late or replayed event
    if entity.get("quantity"):
        sub.quantity = max(1, int(entity["quantity"]))
    sub.current_start = _ts(entity.get("current_start")) or sub.current_start
    sub.current_end = _ts(entity.get("current_end")) or sub.current_end
    if entity.get("short_url"):
        sub.short_url = str(entity["short_url"])[:255]


def _audit(org_id: int, user_id: Optional[int], action: str, detail: str) -> None:
    db.session.add(AuditLog(organization_id=org_id, user_id=user_id, action=action, detail=detail[:255]))


# -- routes ------------------------------------------------------------------------------------------------------
@subscriptions_bp.get("/plans")
def list_plans():
    """Public: the pricing page and Settings both read this."""
    return jsonify(public_plans())


@subscriptions_bp.get("/subscription")
@jwt_required()
def get_subscription():
    org_id = int(get_jwt()["org_id"])
    sub = current_subscription(org_id)
    return jsonify({"subscription": sub.to_dict() if sub else None, "enforced": enforcing(),
                    "camera_limit": camera_limit(org_id),
                    "cameras": Camera.query.filter_by(organization_id=org_id).count(),
                    "configured": bool(_setting("RAZORPAY_KEY_ID") and _setting("RAZORPAY_KEY_SECRET")),
                    **public_plans()})


@subscriptions_bp.post("/subscribe")
@jwt_required()
def subscribe():
    """Owner: start a subscription for N cameras on one of the owner's plans. Returns Razorpay's payment page."""
    org_id, user_id = int(get_jwt()["org_id"]), int(get_jwt_identity())
    body = request.get_json(silent=True) or {}
    plan = next((p for p in plans() if p["key"] == str(body.get("plan_key") or "")), None)
    if plan is None:
        return jsonify({"error": "Choose one of the plans shown", "reason_code": "PLAN_UNKNOWN"}), 400
    try:
        cameras = int(body.get("cameras"))
    except (TypeError, ValueError):
        return jsonify({"error": "cameras must be a whole number"}), 400
    if not 1 <= cameras <= 500:
        return jsonify({"error": "cameras must be between 1 and 500"}), 400
    existing = current_subscription(org_id)
    if existing and existing.status in PAID_STATUSES + ("created",):
        return jsonify({"error": "This shop already has a subscription. Cancel it first to change plans.",
                        "reason_code": "ALREADY_SUBSCRIBED", "subscription": existing.to_dict()}), 409
    try:
        entity = razorpay("POST", "/v1/subscriptions", {
            "plan_id": plan["razorpay_plan_id"], "total_count": plan["total_count"], "quantity": cameras,
            "customer_notify": 1, "notes": {"organization_id": str(org_id), "plan_key": plan["key"]}})
    except BillingNotReady as exc:
        return jsonify({"error": str(exc), "reason_code": "BILLING_NOT_CONFIGURED"}), 503
    except RuntimeError as exc:
        return jsonify({"error": str(exc), "reason_code": "RAZORPAY_ERROR"}), 502
    sub_id = str(entity.get("id") or "")
    if not sub_id.startswith("sub_"):
        return jsonify({"error": "Razorpay did not return a subscription id", "reason_code": "RAZORPAY_ERROR"}), 502
    sub = Subscription(organization_id=org_id, razorpay_subscription_id=sub_id, plan_key=plan["key"],
                       razorpay_plan_id=plan["razorpay_plan_id"], quantity=cameras, status="created",
                       created_by_user_id=user_id)
    _apply_entity(sub, entity)
    db.session.add(sub)
    _audit(org_id, user_id, "SUBSCRIPTION_CREATED", f"{plan['key']} for {cameras} camera(s), {sub_id}")
    db.session.commit()
    return jsonify({"subscription": sub.to_dict(), "key_id": _setting("RAZORPAY_KEY_ID"),
                    "pay_url": sub.short_url}), 201


@subscriptions_bp.post("/verify-payment")
@jwt_required()
def verify_payment():
    """Owner: Razorpay Checkout's success values. Only marks the subscription authenticated; webhooks do the rest."""
    org_id = int(get_jwt()["org_id"])
    body = request.get_json(silent=True) or {}
    sub = current_subscription(org_id)
    if sub is None:
        return jsonify({"error": "No subscription to verify"}), 404
    try:
        _, secret = _keys()
    except BillingNotReady as exc:
        return jsonify({"error": str(exc), "reason_code": "BILLING_NOT_CONFIGURED"}), 503
    payment_id = str(body.get("razorpay_payment_id") or "")
    expected = hmac.new(secret.encode(), f"{payment_id}|{sub.razorpay_subscription_id}".encode(),
                        hashlib.sha256).hexdigest()
    if not payment_id or not hmac.compare_digest(expected, str(body.get("razorpay_signature") or "")):
        _audit(org_id, int(get_jwt_identity()), "PAYMENT_SIGNATURE_BAD", f"for {sub.razorpay_subscription_id}")
        db.session.commit()
        return jsonify({"error": "Payment could not be verified", "reason_code": "SIGNATURE_BAD"}), 400
    if sub.status == "created":
        sub.status = "authenticated"
    _audit(org_id, int(get_jwt_identity()), "PAYMENT_VERIFIED", f"{payment_id} for {sub.razorpay_subscription_id}")
    db.session.commit()
    return jsonify({"subscription": sub.to_dict()})


@subscriptions_bp.post("/cancel")
@jwt_required()
def cancel():
    """Owner: cancel at the end of the paid period (cameras keep working until then)."""
    org_id = int(get_jwt()["org_id"])
    sub = current_subscription(org_id)
    if sub is None or sub.status in FINAL_STATUSES:
        return jsonify({"error": "No running subscription"}), 404
    try:
        entity = razorpay("POST", f"/v1/subscriptions/{sub.razorpay_subscription_id}/cancel",
                          {"cancel_at_cycle_end": 0 if sub.status == "created" else 1})
    except BillingNotReady as exc:
        return jsonify({"error": str(exc), "reason_code": "BILLING_NOT_CONFIGURED"}), 503
    except RuntimeError as exc:
        return jsonify({"error": str(exc), "reason_code": "RAZORPAY_ERROR"}), 502
    _apply_entity(sub, entity)
    _audit(org_id, int(get_jwt_identity()), "SUBSCRIPTION_CANCEL_REQUESTED",
           f"{sub.razorpay_subscription_id}, status {sub.status}")
    db.session.commit()
    return jsonify({"subscription": sub.to_dict()})


@subscriptions_bp.post("/razorpay/webhook")
def razorpay_webhook():
    """Razorpay's server calls this. Signed with the webhook secret; each event id is applied once."""
    secret = _setting("RAZORPAY_WEBHOOK_SECRET")
    if not secret:
        return jsonify({"error": "RAZORPAY_WEBHOOK_SECRET is not set"}), 503
    raw = request.get_data()
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, (request.headers.get("X-Razorpay-Signature") or "").strip()):
        return jsonify({"error": "Invalid signature"}), 401
    try:
        payload = json.loads(raw.decode("utf-8"))
    except ValueError:
        return jsonify({"error": "Body is not JSON"}), 400
    event_name = str(payload.get("event") or "")
    event_id = (request.headers.get("x-razorpay-event-id") or "").strip()
    entity = ((payload.get("payload") or {}).get("subscription") or {}).get("entity") or {}
    sub_id = str(entity.get("id") or "")
    if not event_name.startswith("subscription.") or not sub_id:
        return jsonify({"ok": True, "ignored": "not a subscription event"})
    sub = Subscription.query.filter_by(razorpay_subscription_id=sub_id).first()
    if sub is None:  # not ours (or already closed): acknowledge so Razorpay stops retrying
        current_app.logger.info("Razorpay event %s for unknown subscription ignored", event_name)
        return jsonify({"ok": True, "ignored": "unknown subscription"})
    if not event_id:
        event_id = "sha256:" + hashlib.sha256(raw).hexdigest()[:56]
    if BillingEvent.query.filter_by(razorpay_event_id=event_id).first():
        return jsonify({"ok": True, "duplicate": True})
    created = int(payload.get("created_at") or 0)
    applied = not (sub.last_event_at and created and created < sub.last_event_at)
    before = sub.status
    if applied:
        _apply_entity(sub, entity)
        sub.last_event_at = max(created, sub.last_event_at or 0) or None
    db.session.add(BillingEvent(organization_id=sub.organization_id, razorpay_event_id=event_id[:64],
                                event=event_name[:48], razorpay_subscription_id=sub_id, applied=applied))
    _audit(sub.organization_id, None, "RAZORPAY_EVENT",
           f"{event_name} {sub_id}: {before} -> {sub.status}{'' if applied else ' (older event, not applied)'}")
    try:
        db.session.commit()
    except IntegrityError:  # the same event delivered twice at once: the other copy was applied
        db.session.rollback()
        return jsonify({"ok": True, "duplicate": True})
    return jsonify({"ok": True, "status": sub.status, "applied": applied})
