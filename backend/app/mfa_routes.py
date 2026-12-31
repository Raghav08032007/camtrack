"""MFA (TOTP authenticator codes).

Endpoints:
  POST /api/auth/mfa/setup    a new secret to scan (only while MFA is off; the secret is never shown again)
  POST /api/auth/mfa/enable   turn MFA on with the first code
  POST /api/auth/mfa/disable  turn MFA off with a current code
  POST /api/auth/mfa/verify   second step of sign-in: the "MFA pending" token from /api/auth/login plus a code

Phase 12 hardening (the earlier version issued full tokens for an email and a code, with no password, and login
never asked for the code):
- Sign-in with MFA on returns only a 5-minute "MFA pending" token. Every other endpoint refuses it
  (roles.guard_request), and /verify accepts nothing else.
- 5 wrong codes end a pending token; a code's 30-second step can be used only once (``User.mfa_last_step``).
- Secrets are stored Fernet-encrypted with the app's key and covered by key rotation.
"""

from __future__ import annotations

import hmac
import threading
import time
from datetime import timedelta
from typing import Optional

import pyotp
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import create_access_token, decode_token, get_jwt, get_jwt_identity, jwt_required

from backend.app.account_email import must_confirm
from backend.app.extensions import db
from backend.app.models import AuditLog, User
from edge_core.crypto import decrypt_secret, encrypt_secret

mfa_bp = Blueprint("mfa", __name__, url_prefix="/api/auth/mfa")

APP_NAME = "CamTrack"
PENDING_MINUTES = 5
MAX_CODE_TRIES = 5
_tries: dict[str, int] = {}  # by pending token id (jti); the server runs one process (DECISIONS.md section 11)
_tries_lock = threading.Lock()


def secret_of(user: User) -> Optional[str]:
    """The plain TOTP secret. A value stored before Phase 12 (plain base32) is encrypted on the spot."""
    raw = user.mfa_secret
    if not raw:
        return None
    key = current_app.config["FERNET_KEY"]
    if raw.startswith("gAAAA"):
        return decrypt_secret(raw, key)
    user.mfa_secret = encrypt_secret(raw, key)
    return raw


def _set_secret(user: User, plain: Optional[str]) -> None:
    user.mfa_secret = encrypt_secret(plain, current_app.config["FERNET_KEY"]) if plain else None


def check_code(user: User, code: str, now: Optional[float] = None) -> bool:
    """A 6-digit code for this or the neighbouring 30-second step, not used before."""
    secret = secret_of(user)
    code = (code or "").strip()
    if not secret or not (len(code) == 6 and code.isdigit()):
        return False
    totp = pyotp.TOTP(secret)
    now = time.time() if now is None else now
    for offset in (-1, 0, 1):
        at = now + offset * totp.interval
        step = int(at // totp.interval)
        if hmac.compare_digest(totp.at(at), code):
            if user.mfa_last_step is not None and step <= user.mfa_last_step:
                return False  # already used
            user.mfa_last_step = step
            return True
    return False


def pending_token(user: User) -> str:
    return create_access_token(identity=str(user.id), additional_claims={"mfa_pending": True, "sv": user.session_version},
                               expires_delta=timedelta(minutes=PENDING_MINUTES))


def full_tokens(user: User) -> dict:
    from backend.app.auth_routes import _tokens_for

    return _tokens_for(user)


def _me() -> Optional[User]:
    return User.query.filter_by(id=int(get_jwt_identity()), organization_id=int(get_jwt()["org_id"])).first()


def _audit(user: User, action: str, detail: str) -> None:
    db.session.add(AuditLog(organization_id=user.organization_id, user_id=user.id, action=action, detail=detail))


@mfa_bp.post("/setup")
@jwt_required()
def setup():
    """A fresh secret to add to an authenticator app. Refused while MFA is on, so a session cannot read it."""
    user = _me()
    if not user:
        return jsonify({"error": "User not found"}), 404
    if user.mfa_enabled:
        return jsonify({"error": "MFA is already on. Turn it off with a current code first.",
                        "reason_code": "MFA_ALREADY_ON"}), 409
    plain = pyotp.random_base32()
    _set_secret(user, plain)
    user.mfa_last_step = None
    db.session.commit()
    from edge_core.qr import generate_qr_svg

    uri = pyotp.TOTP(plain).provisioning_uri(name=user.email, issuer_name=APP_NAME)
    return jsonify({
        "secret": plain,
        "provisioning_uri": uri,
        "qr_svg": generate_qr_svg(uri),  # drawn by the server from this URI only
        "mfa_enabled": False,
        "instructions": "Add this to your authenticator app, then send the 6-digit code to /api/auth/mfa/enable.",
    })


@mfa_bp.post("/enable")
@jwt_required()
def enable():
    user = _me()
    if not user or not user.mfa_secret:
        return jsonify({"error": "Run /api/auth/mfa/setup first"}), 400
    if user.mfa_enabled:
        return jsonify({"error": "MFA is already on"}), 409
    if not check_code(user, str((request.get_json(silent=True) or {}).get("otp_code", ""))):
        db.session.commit()
        return jsonify({"error": "Wrong or already used code"}), 401
    user.mfa_enabled = True
    _audit(user, "MFA_ENABLED", f"{user.email} turned MFA on")
    db.session.commit()
    return jsonify({"message": "MFA is on", "mfa_enabled": True})


@mfa_bp.post("/disable")
@jwt_required()
def disable():
    user = _me()
    if not user or not user.mfa_enabled:
        return jsonify({"error": "MFA is not on"}), 400
    if not check_code(user, str((request.get_json(silent=True) or {}).get("otp_code", ""))):
        db.session.commit()
        return jsonify({"error": "Wrong or already used code"}), 401
    user.mfa_enabled = False
    _set_secret(user, None)
    user.mfa_last_step = None
    _audit(user, "MFA_DISABLED", f"{user.email} turned MFA off")
    db.session.commit()
    return jsonify({"message": "MFA is off", "mfa_enabled": False})


@mfa_bp.post("/verify")
def verify():
    """Second sign-in step: {"mfa_token": "<from /api/auth/login>", "otp_code": "123456"}."""
    payload = request.get_json(silent=True) or {}
    token = str(payload.get("mfa_token") or "").strip()
    refused = jsonify({"error": "Sign in again: this step needs the token from the password step.",
                       "reason_code": "MFA_TOKEN_INVALID"}), 401
    if not token:
        return refused
    try:
        claims = decode_token(token)
    except Exception:
        return refused
    if not claims.get("mfa_pending") or claims.get("type") != "access":
        return refused
    jti = str(claims.get("jti"))
    with _tries_lock:
        if _tries.get(jti, 0) >= MAX_CODE_TRIES:
            return jsonify({"error": "Too many wrong codes. Sign in again.", "reason_code": "MFA_TOO_MANY"}), 429
    user = db.session.get(User, int(claims["sub"]))
    if user is None or not user.mfa_enabled or int(claims.get("sv") or 0) != user.session_version:
        return refused
    if not check_code(user, str(payload.get("otp_code", ""))):
        with _tries_lock:
            _tries[jti] = _tries.get(jti, 0) + 1
            left = MAX_CODE_TRIES - _tries[jti]
        _audit(user, "MFA_CODE_WRONG", f"wrong code for {user.email}")
        db.session.commit()
        return jsonify({"error": f"Wrong or already used code. {left} tries left.", "reason_code": "MFA_CODE_WRONG"}), 401
    with _tries_lock:
        _tries[jti] = MAX_CODE_TRIES  # a pending token works once
    _audit(user, "MFA_LOGIN", f"{user.email} signed in with MFA")
    db.session.commit()
    return jsonify({"message": "MFA verified", **full_tokens(user), "user": user.to_dict(), "confirm_email": must_confirm(user)})
