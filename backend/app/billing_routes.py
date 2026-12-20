"""Production readiness: DPDP Compliance Pack, WhatsApp Cloud API, and Razorpay Billing."""

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from urllib import request as urlrequest

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.models import AlertChannel, AuditLog, Camera, Event, Organization

billing_bp = Blueprint("billing", __name__, url_prefix="/api")


def _org_id() -> int:
    return int(get_jwt()["org_id"])


@billing_bp.get("/compliance/dpdp-pack")
@jwt_required()
def dpdp_compliance_pack():
    """Return printable DPDP premises signage, employee notice, and retention summary."""
    org = db.session.get(Organization, _org_id())
    org_name = org.name if org else "Business"
    blur_on = org.privacy_blur_default if org else True

    signage_text = (
        f"NOTICE: CCTV MONITORING IN PROGRESS\n"
        f"Premises: {org_name}\n"
        f"Purpose: Safety, loss prevention, and operational quality.\n"
        f"Privacy: {'Faces are auto-blurred by default.' if blur_on else 'Access is role-restricted and audit-logged.'}\n"
        f"Contact the site manager for data access or deletion requests under DPDP Rules."
    )
    employee_notice = (
        f"{org_name} uses aggregate zone-level CCTV analytics for safety and loss prevention. "
        f"No per-employee productivity scoring or default facial recognition is performed."
    )
    return jsonify(
        {
            "organization_name": org_name,
            "privacy_blur_default": blur_on,
            "signage_text": signage_text,
            "employee_notice": employee_notice,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
    )


@billing_bp.post("/integrations/whatsapp-send")
@jwt_required()
def send_whatsapp_template():
    """Send a WhatsApp Business Cloud API utility message when feature-flagged and configured."""
    if os.getenv("ENABLE_WHATSAPP_CLOUD_API", "false").lower() != "true":
        return jsonify(
            {
                "sent": False,
                "feature_enabled": False,
                "configured": False,
                "detail": "WhatsApp Cloud API is disabled by default. Set ENABLE_WHATSAPP_CLOUD_API=true alongside WHATSAPP_TOKEN and WHATSAPP_PHONE_ID (see docs/INTEGRATIONS_SETUP.md).",
            }
        ), 403

    payload = request.get_json(silent=True) or {}
    to_number = (payload.get("to") or "").strip()
    message_text = (payload.get("message") or "").strip()
    if not to_number or not message_text:
        return jsonify({"error": "to and message are required"}), 400

    wa_token = os.getenv("WHATSAPP_TOKEN", "")
    wa_phone_id = os.getenv("WHATSAPP_PHONE_ID", "")
    if not wa_token or not wa_phone_id:
        return jsonify(
            {
                "sent": False,
                "feature_enabled": True,
                "configured": False,
                "detail": "Set WHATSAPP_TOKEN and WHATSAPP_PHONE_ID in .env to enable live WhatsApp Cloud API delivery.",
            }
        ), 400

    url = f"https://graph.facebook.com/v20.0/{wa_phone_id}/messages"
    body = json.dumps(
        {
            "messaging_product": "whatsapp",
            "to": to_number,
            "type": "text",
            "text": {"body": message_text},
        }
    ).encode("utf-8")
    req = urlrequest.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {wa_token}"},
        method="POST",
    )
    try:
        with urlrequest.urlopen(req, timeout=5.0) as resp:
            return jsonify({"sent": True, "configured": True, "response": json.loads(resp.read().decode("utf-8"))})
    except Exception as exc:
        return jsonify({"sent": False, "configured": True, "detail": str(exc)}), 502


@billing_bp.post("/billing/create-order")
@jwt_required()
def create_razorpay_order():
    """Create a Razorpay subscription order if RAZORPAY_KEY_ID & SECRET are configured."""
    if str(get_jwt().get("role") or "owner") != "owner":
        return jsonify({"error": "Forbidden: only organization owner can manage billing"}), 403
    payload = request.get_json(silent=True) or {}
    plan_id = (payload.get("plan_id") or "starter").strip()
    cameras = max(1, int(payload.get("cameras") or 1))
    prices = {"starter": 399, "growth": 599, "chain": 799}
    amount_inr = prices.get(plan_id, 399) * cameras

    key_id = os.getenv("RAZORPAY_KEY_ID", "")
    key_secret = os.getenv("RAZORPAY_KEY_SECRET", "")
    if not key_id or not key_secret:
        return jsonify(
            {
                "created": False,
                "configured": False,
                "plan_id": plan_id,
                "cameras": cameras,
                "amount_inr": amount_inr,
                "detail": "Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in .env to enable live checkout.",
            }
        ), 400

    auth_b64 = base64.b64encode(f"{key_id}:{key_secret}".encode("utf-8")).decode("ascii")
    body = json.dumps({"amount": amount_inr * 100, "currency": "INR", "receipt": f"ct_{_org_id()}_{plan_id}"}).encode("utf-8")
    req = urlrequest.Request(
        "https://api.razorpay.com/v1/orders",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Basic {auth_b64}"},
        method="POST",
    )
    try:
        with urlrequest.urlopen(req, timeout=5.0) as resp:
            return jsonify({"created": True, "configured": True, "order": json.loads(resp.read().decode("utf-8"))})
    except Exception as exc:
        return jsonify({"created": False, "configured": True, "detail": str(exc)}), 502


@billing_bp.post("/integrations/whatsapp-bot")
@jwt_required()
def whatsapp_camera_bot():
    """
    WhatsApp Camera Bot command handler.
    Supports commands like: 'counter now', 'report', 'health', 'இன்று', 'आज'.
    """
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    cmd = (payload.get("command") or "").strip().lower()
    if not cmd:
        return jsonify({"error": "command is required (e.g. 'counter now', 'report', 'health')"}), 400

    cams = Camera.query.filter_by(organization_id=org_id).all()
    events = Event.query.filter_by(organization_id=org_id).order_by(Event.occurred_at.desc()).limit(25).all()
    online = sum(1 for c in cams if c.status == "online")
    high = sum(1 for e in events if e.severity == "high")

    if any(w in cmd for w in ("counter", "snapshot", "now", "கவுண்டர்", "काउंटर")):
        target_cam = cams[0] if cams else None
        reply = (
            f"Live check for '{target_cam.name}' ({target_cam.status}). Snapshot ready at /api/cameras/{target_cam.id}/snapshot."
            if target_cam
            else "No cameras registered yet. Open Add Camera Wizard to add one."
        )
        return jsonify({
            "intent": "snapshot",
            "reply": reply,
            "snapshot_url": f"/api/cameras/{target_cam.id}/snapshot" if target_cam else None,
        })

    if any(w in cmd for w in ("health", "offline", "status", "कैमरा")):
        return jsonify({
            "intent": "health",
            "reply": f"Camera health: {online}/{len(cams)} online.",
            "online": online,
            "total": len(cams),
        })

    # Default: 'report', 'today', 'இன்று', 'आज'
    org = db.session.get(Organization, org_id)
    org_name = org.name if org else "Your Shop"
    return jsonify({
        "intent": "report",
        "reply": f"{org_name}: {online}/{len(cams)} cameras online, {len(events)} recent events ({high} high-severity).",
        "events_count": len(events),
        "high_severity": high,
    })


@billing_bp.get("/integrations/status")
@jwt_required()
def integrations_status():
    """Return non-secret readiness status for notifications and billing integrations."""
    oid = _org_id()
    org = db.session.get(Organization, oid)
    tg = AlertChannel.query.filter_by(organization_id=oid, type="telegram", enabled=True).first()
    wp = AlertChannel.query.filter_by(organization_id=oid, type="web_push", enabled=True).first()
    return jsonify(
        {
            "telegram": {"enabled": tg is not None},
            "web_push": {"enabled": wp is not None},
            "whatsapp": {
                "feature_enabled": os.getenv("ENABLE_WHATSAPP_CLOUD_API", "false").lower() == "true",
                "credentials_configured": bool(os.getenv("WHATSAPP_TOKEN") and os.getenv("WHATSAPP_PHONE_ID")),
            },
            "razorpay": {
                "credentials_configured": bool(os.getenv("RAZORPAY_KEY_ID") and os.getenv("RAZORPAY_KEY_SECRET")),
                "webhook_secret_configured": bool(os.getenv("RAZORPAY_WEBHOOK_SECRET")),
                "subscription_tier": org.subscription_tier if org else "starter",
            },
        }
    )


@billing_bp.post("/billing/razorpay/webhook")
def razorpay_webhook():
    """Verify HMAC-SHA256 Razorpay webhook signature and sync organization subscription tier."""
    secret = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
    if not secret:
        return jsonify({"error": "RAZORPAY_WEBHOOK_SECRET is not configured"}), 503

    provided_sig = (request.headers.get("X-Razorpay-Signature") or "").strip()
    raw_body = request.get_data()
    expected_sig = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if not provided_sig or not hmac.compare_digest(expected_sig, provided_sig):
        return jsonify({"error": "Invalid Razorpay webhook signature"}), 401

    payload = request.get_json(silent=True) or {}
    event_name = (payload.get("event") or "").strip()
    sub_entity = (payload.get("payload") or {}).get("subscription", {}).get("entity", {})
    pay_entity = (payload.get("payload") or {}).get("payment", {}).get("entity", {})
    notes = sub_entity.get("notes") or pay_entity.get("notes") or {}

    try:
        target_org_id = int(notes.get("organization_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Missing or invalid notes.organization_id"}), 400

    org = db.session.get(Organization, target_org_id)
    if org is None:
        return jsonify({"error": "Organization not found"}), 404

    plan_id = str(notes.get("plan_id") or "growth").strip().lower()
    if event_name in ("subscription.activated", "subscription.charged", "payment.captured"):
        org.subscription_tier = plan_id if plan_id in ("starter", "growth", "chain", "professional") else "growth"
    elif event_name in ("subscription.cancelled", "subscription.halted"):
        org.subscription_tier = "free"

    db.session.add(
        AuditLog(
            organization_id=org.id,
            action="RAZORPAY_WEBHOOK",
            detail=f"event={event_name} tier={org.subscription_tier}",
        )
    )
    db.session.commit()
    return jsonify({"ok": True, "event": event_name, "organization_id": org.id, "subscription_tier": org.subscription_tier})
