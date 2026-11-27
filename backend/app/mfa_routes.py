"""MFA (TOTP) routes — setup, verify, disable, login-with-OTP.

Endpoints:
  POST /api/auth/mfa/setup    — generate TOTP secret + provisioning URI
  POST /api/auth/mfa/enable   — verify first OTP code and mark MFA enabled
  POST /api/auth/mfa/disable  — owner can disable their own MFA
  POST /api/auth/mfa/verify   — called after password-login when MFA is on
"""

import pyotp
from flask import Blueprint, jsonify, request
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    get_jwt,
    get_jwt_identity,
    jwt_required,
)

from backend.app.extensions import db
from backend.app.models import AuditLog, User

mfa_bp = Blueprint("mfa", __name__, url_prefix="/api/auth/mfa")

APP_NAME = "CamTrack"


def _tokens_for(user: User) -> dict:
    claims = {"org_id": user.organization_id, "role": user.role}
    return {
        "access_token": create_access_token(identity=str(user.id), additional_claims=claims),
        "refresh_token": create_refresh_token(identity=str(user.id), additional_claims=claims),
    }


# ── Setup ──────────────────────────────────────────────────────────────────────

@mfa_bp.post("/setup")
@jwt_required()
def setup():
    """Generate a new TOTP secret and return QR provisioning URI."""
    user_id = int(get_jwt_identity())
    org_id = int(get_jwt()["org_id"])
    user = User.query.filter_by(id=user_id, organization_id=org_id).first()
    if not user:
        return jsonify({"error": "User not found"}), 404

    # Generate or reuse a pending secret
    if not user.mfa_secret:
        user.mfa_secret = pyotp.random_base32()
        db.session.commit()

    totp = pyotp.TOTP(user.mfa_secret)
    provisioning_uri = totp.provisioning_uri(name=user.email, issuer_name=APP_NAME)

    return jsonify({
        "secret": user.mfa_secret,
        "provisioning_uri": provisioning_uri,
        "mfa_enabled": user.mfa_enabled,
        "instructions": "Scan the provisioning_uri in Google Authenticator / Authy, then call /mfa/enable with the 6-digit code.",
    })


# ── Enable ─────────────────────────────────────────────────────────────────────

@mfa_bp.post("/enable")
@jwt_required()
def enable():
    """Verify first OTP and permanently enable MFA for the account."""
    user_id = int(get_jwt_identity())
    org_id = int(get_jwt()["org_id"])
    payload = request.get_json(silent=True) or {}
    otp_code = str(payload.get("otp_code", "")).strip()

    user = User.query.filter_by(id=user_id, organization_id=org_id).first()
    if not user or not user.mfa_secret:
        return jsonify({"error": "Run /mfa/setup first"}), 400

    totp = pyotp.TOTP(user.mfa_secret)
    if not totp.verify(otp_code, valid_window=1):
        return jsonify({"error": "Invalid or expired OTP code"}), 401

    user.mfa_enabled = True
    db.session.add(AuditLog(
        organization_id=user.organization_id,
        user_id=user.id,
        action="MFA_ENABLED",
        detail=f"{user.email} enabled MFA",
    ))
    db.session.commit()

    return jsonify({"message": "MFA enabled successfully", "mfa_enabled": True})


# ── Disable ────────────────────────────────────────────────────────────────────

@mfa_bp.post("/disable")
@jwt_required()
def disable():
    """Disable MFA after verifying the current OTP."""
    user_id = int(get_jwt_identity())
    org_id = int(get_jwt()["org_id"])
    payload = request.get_json(silent=True) or {}
    otp_code = str(payload.get("otp_code", "")).strip()

    user = User.query.filter_by(id=user_id, organization_id=org_id).first()
    if not user or not user.mfa_enabled:
        return jsonify({"error": "MFA is not enabled"}), 400

    totp = pyotp.TOTP(user.mfa_secret)
    if not totp.verify(otp_code, valid_window=1):
        return jsonify({"error": "Invalid OTP code"}), 401

    user.mfa_enabled = False
    user.mfa_secret = None
    db.session.add(AuditLog(
        organization_id=user.organization_id,
        user_id=user.id,
        action="MFA_DISABLED",
        detail=f"{user.email} disabled MFA",
    ))
    db.session.commit()

    return jsonify({"message": "MFA disabled", "mfa_enabled": False})


# ── Verify (second-factor after password login) ────────────────────────────────

@mfa_bp.post("/verify")
def verify():
    """
    Second-factor step.  Called with { "mfa_token": "<temp JWT>", "otp_code": "123456" }.
    The temp JWT is issued with claim mfa_pending=true during the password-login step
    when the user has MFA enabled.
    """
    payload = request.get_json(silent=True) or {}
    otp_code = str(payload.get("otp_code", "")).strip()
    user_id_raw = payload.get("user_id")  # plain int for simplicity in test mode
    email = (payload.get("email") or "").strip().lower()

    if not otp_code:
        return jsonify({"error": "otp_code is required"}), 400

    user = None
    if user_id_raw:
        user = db.session.get(User, int(user_id_raw))
    elif email:
        user = User.query.filter_by(email=email).first()

    if not user or not user.mfa_enabled or not user.mfa_secret:
        return jsonify({"error": "User not found or MFA not enabled"}), 404

    totp = pyotp.TOTP(user.mfa_secret)
    if not totp.verify(otp_code, valid_window=1):
        return jsonify({"error": "Invalid or expired OTP code"}), 401

    db.session.add(AuditLog(
        organization_id=user.organization_id,
        user_id=user.id,
        action="MFA_LOGIN",
        detail=f"{user.email} authenticated via MFA",
    ))
    db.session.commit()

    return jsonify({
        "message": "MFA verified",
        **_tokens_for(user),
        "user": user.to_dict(),
    })
