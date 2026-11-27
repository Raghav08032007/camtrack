"""Phase 6: One-QR Installer Partner Portal, WhatsApp Utility Preview, and Public SMB Pricing."""

from datetime import datetime, timedelta, timezone
import secrets

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required

from backend.app.extensions import db
from backend.app.models import AuditLog, Camera, Event, InstallerToken, Organization
from edge_core.qr import generate_qr_svg

partner_bp = Blueprint("partner", __name__, url_prefix="/api")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _org_id() -> int:
    return int(get_jwt()["org_id"])


@partner_bp.post("/installer/qr")
@jwt_required()
def create_installer_qr():
    org_id = _org_id()
    payload = request.get_json(silent=True) or {}
    installer_name = (payload.get("installer_name") or "Partner Installer").strip()
    commission_pct = float(payload.get("commission_pct") or 20.0)
    base_url = (payload.get("base_url") or request.host_url.rstrip("/")).strip()

    token = secrets.token_urlsafe(12)
    rec = InstallerToken(
        organization_id=org_id,
        token=token,
        installer_name=installer_name,
        commission_pct=commission_pct,
    )
    db.session.add(rec)
    db.session.add(
        AuditLog(
            organization_id=org_id,
            user_id=int(get_jwt_identity()),
            action="CREATE_INSTALLER_QR",
            detail=f"Generated One-QR onboarding for '{installer_name}' ({commission_pct}% partner share)",
        )
    )
    db.session.commit()

    onboarding_url = f"{base_url}/register?installer_token={token}"
    svg = generate_qr_svg(onboarding_url)
    return jsonify(
        {
            "installer": rec.to_dict(),
            "onboarding_url": onboarding_url,
            "qr_svg": svg,
            "checklist": [
                "1. Scan QR to link installer partner code",
                "2. Connect RTSP/ONVIF cameras & verify Online status",
                "3. Draw intrusion/queue zones on live snapshot",
                "4. Hand over encrypted account to business owner",
            ],
        }
    ), 201


@partner_bp.get("/installer/tokens")
@jwt_required()
def list_installer_tokens():
    org_id = _org_id()
    tokens = InstallerToken.query.filter_by(organization_id=org_id).order_by(InstallerToken.created_at.desc()).all()
    return jsonify({"tokens": [t.to_dict() for t in tokens]})


@partner_bp.get("/reports/whatsapp-preview")
@jwt_required()
def whatsapp_utility_preview():
    """Render a WhatsApp Business utility template preview in English, Tamil, or Hindi."""
    org_id = _org_id()
    lang = (request.args.get("lang") or "en").lower()
    org = db.session.get(Organization, org_id)
    cutoff = _utcnow() - timedelta(hours=24)

    cams = Camera.query.filter_by(organization_id=org_id).all()
    online = sum(1 for c in cams if c.status == "online")
    events_count = Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= cutoff).count()
    org_name = org.name if org else "Your Business"

    if lang == "ta":
        msg = (
            f"🌅 *CamTrack காலை அறிக்கை — {org_name}*\n"
            f"📷 கேமராக்கள்: {online}/{len(cams)} ஆன்லைன்\n"
            f"🚨 கடந்த 24 மணி நேர நிகழ்வுகள்: {events_count}\n"
            f"✅ விவரங்கள் & கிளிப்களை பார்க்க டாஷ்போர்டை திறக்கவும்."
        )
    elif lang == "hi":
        msg = (
            f"🌅 *CamTrack सुबह की रिपोर्ट — {org_name}*\n"
            f"📷 कैमरे: {online}/{len(cams)} ऑनलाइन\n"
            f"🚨 पिछले 24 घंटे की घटनाएं: {events_count}\n"
            f"✅ क्लिप्स और विवरण देखने के लिए डैशबोर्ड खोलें।"
        )
    else:
        msg = (
            f"🌅 *CamTrack Morning Report — {org_name}*\n"
            f"📷 Cameras: {online}/{len(cams)} online\n"
            f"🚨 Events (24h): {events_count}\n"
            f"✅ Open your dashboard to review clips and rate alerts 👍/👎."
        )

    return jsonify(
        {
            "template_category": "UTILITY",
            "estimated_cost_inr": 0.136,
            "language": lang,
            "message": msg,
        }
    )


@partner_bp.get("/public/pricing")
def public_pricing():
    """Public, transparent SMB pricing page data (no quote-only gates)."""
    return jsonify(
        {
            "currency": "INR",
            "plans": [
                {
                    "id": "starter",
                    "name": "Starter Shop",
                    "price_per_camera_month": 399,
                    "features": [
                        "Works on existing RTSP/ONVIF cameras",
                        "60s camera health & offline alerts",
                        "Motion & intrusion zones + 15s clips",
                        "Telegram alerts & Daily Owner Report",
                    ],
                },
                {
                    "id": "growth",
                    "name": "Growth Store / Kitchen",
                    "price_per_camera_month": 599,
                    "features": [
                        "Everything in Starter",
                        "Walk-away queue counter & PPE safety checks",
                        "POS CSV exception matching & SOP spot checks",
                        "WhatsApp morning report (EN / TA / HI)",
                    ],
                },
                {
                    "id": "chain",
                    "name": "Multi-Branch Chain",
                    "price_per_camera_month": 799,
                    "features": [
                        "Everything in Growth",
                        "Multi-branch outlet ranking & benchmarks",
                        "One-QR installer partner portal",
                        "Tamper-proof SHA-256 evidence packs",
                    ],
                },
            ],
        }
    )
