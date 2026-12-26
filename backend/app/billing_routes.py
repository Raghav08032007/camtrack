"""Privacy notices (signage and staff notice), the WhatsApp Cloud API test send, and integration status.

Phase 12: billing moved to billing.py (Razorpay Subscriptions). The one-off order endpoint (invented prices), the
webhook that upgraded a shop on any captured payment, and a "WhatsApp bot" that no screen used were removed."""

from datetime import datetime, timezone
import json
import os
from urllib import request as urlrequest

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.models import AlertChannel, Organization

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

    # Phase 12: only what CamTrack does. Face blur is best effort and covers what leaves the shop PC (alert photos
    # and clips, live view, footage pulled for viewing), not the recordings kept on the shop PC.
    days = org.retention_days if org else 30
    signage_text = (
        "NOTICE: CCTV CAMERAS IN USE\n"
        f"Premises: {org_name}\n"
        "Purpose: safety and loss prevention.\n"
        f"Recordings are kept on this shop's computer for up to {days} days, then deleted.\n"
        + ("Faces are blurred automatically in pictures and clips sent off the premises (this can miss some faces).\n"
           if blur_on else "")
        + "To see or delete footage of yourself, ask the shop owner or manager."
    )
    employee_notice = (
        f"{org_name} uses CCTV with CamTrack for safety and loss prevention. CamTrack counts people and spots events "
        "in camera areas; it does not recognise faces and does not score individual staff. "
        + ("Staff presence records are kept only for staff who have agreed to them. " )
        + f"Alert pictures and clips are deleted after {days} days."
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


@billing_bp.get("/integrations/status")
@jwt_required()
def integrations_status():
    """Return non-secret readiness status for notifications and billing integrations."""
    from backend.app.billing import current_subscription

    oid = _org_id()
    sub = current_subscription(oid)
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
                "subscription_status": sub.status if sub else None,
            },
        }
    )
