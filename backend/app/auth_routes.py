"""Authentication routes: register org+owner, login, refresh, me. Emails about the account are in account_email.py."""

import threading
import time

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    get_jwt,
    get_jwt_identity,
    jwt_required,
)
from werkzeug.security import check_password_hash, generate_password_hash

from backend.app import account_email
from backend.app.extensions import db
from backend.app.models import AuditLog, Organization, Site, User

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

# Phase 12: wrong passwords are counted per account (any address), on top of the per-address limit, and an unknown
# email costs the same time as a wrong password, so neither the answer nor its timing says whether an account exists.
_DUMMY_HASH = generate_password_hash("not-a-real-password-used-only-for-equal-timing")
_fails: dict[str, list[float]] = {}  # by email; the server runs one process (DECISIONS.md section 11)
_fails_lock = threading.Lock()


def _locked_for(email: str, now: float) -> int:
    """Seconds this account is still locked for, or 0."""
    limit = int(current_app.config.get("LOGIN_MAX_FAILS", 10))
    window = float(current_app.config.get("LOGIN_FAIL_WINDOW_S", 900))
    with _fails_lock:
        recent = [t for t in _fails.get(email, []) if now - t < window]
        _fails[email] = recent
        return int(window - (now - recent[0])) + 1 if len(recent) >= limit else 0


def _note_fail(email: str, now: float) -> None:
    with _fails_lock:
        _fails.setdefault(email, []).append(now)


def forget_fails(email: str) -> None:
    with _fails_lock:
        _fails.pop(email, None)


def _claims(user: User) -> dict:
    return {"org_id": user.organization_id, "role": user.role, "sv": user.session_version}


def _tokens_for(user: User) -> dict[str, str]:
    claims = _claims(user)
    return {
        "access_token": create_access_token(identity=str(user.id), additional_claims=claims),
        "refresh_token": create_refresh_token(identity=str(user.id), additional_claims=claims),
    }


@auth_bp.post("/register")
def register():
    """Register a new organization, its owner user, and a default site."""
    payload = request.get_json(silent=True) or {}
    org_name = (payload.get("organization_name") or "").strip()
    name = (payload.get("name") or "").strip()
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""
    business_type = (payload.get("business_type") or "retail").strip()

    if not org_name or not name or not email or len(password) < 6:
        return jsonify({"error": "organization_name, name, email, and password (>=6 chars) are required"}), 400
    problem = account_email.address_problem(email) or account_email.password_problem(password)
    if problem:
        return jsonify({"error": problem, "reason_code": "INVALID_INPUT"}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({"error": "Email already registered", "reason_code": "EMAIL_TAKEN"}), 409
    if account_email.too_many_signups():
        return jsonify({"error": "Too many new accounts from this connection. Try again in an hour.", "reason_code": "RATE_LIMITED"}), 429

    org = Organization(name=org_name, business_type=business_type)
    db.session.add(org)
    db.session.flush()

    user = User(
        organization_id=org.id,
        email=email,
        name=name,
        password_hash=generate_password_hash(password),
        role="owner",
    )
    db.session.add(user)

    default_site = Site(organization_id=org.id, name="Main Site")
    db.session.add(default_site)
    db.session.flush()
    from backend.app.alerts import ensure_default_rule

    ensure_default_rule(org.id)  # every alert at medium or above goes to every channel the owner sets up

    db.session.add(
        AuditLog(
            organization_id=org.id,
            user_id=user.id,
            action="REGISTER_ORG",
            detail=f"Registered organization '{org.name}' and owner {user.email}",
        )
    )
    db.session.commit()
    confirm = account_email.must_confirm(user)
    sent = confirm and account_email.send_confirm_code(user, payload.get("lang"))[0]

    return jsonify(
        {
            **_tokens_for(user),
            "user": user.to_dict(),
            "organization": org.to_dict(),
            "confirm_email": confirm,
            "email_sent": sent,
        }
    ), 201


@auth_bp.post("/login")
def login():
    """Authenticate user and return JWT access + refresh tokens."""
    payload = request.get_json(silent=True) or {}
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""

    now = time.time()
    wait = _locked_for(email, now)
    if wait:
        return jsonify({"error": f"Too many wrong passwords for this account. Try again in {wait // 60 + 1} minutes.",
                        "reason_code": "ACCOUNT_LOCKED"}), 429
    user = User.query.filter_by(email=email).first()
    ok = check_password_hash(user.password_hash if user else _DUMMY_HASH, password)
    if not user or not ok:
        _note_fail(email, now)
        return jsonify({"error": "Invalid email or password"}), 401
    forget_fails(email)

    if user.mfa_enabled:  # Phase 12: the password alone is not enough
        from backend.app.mfa_routes import pending_token

        return jsonify({"mfa_required": True, "mfa_token": pending_token(user),
                        "detail": "Send the 6-digit code from your authenticator app to /api/auth/mfa/verify."})

    org = db.session.get(Organization, user.organization_id)
    db.session.add(
        AuditLog(
            organization_id=user.organization_id,
            user_id=user.id,
            action="LOGIN",
            detail=f"User {user.email} logged in",
        )
    )
    db.session.commit()

    return jsonify(
        {
            **_tokens_for(user),
            "user": user.to_dict(),
            "organization": org.to_dict() if org else None,
            "confirm_email": account_email.must_confirm(user),
        }
    )


@auth_bp.post("/refresh")
@jwt_required(refresh=True)
def refresh():
    """Issue a new access token from a valid refresh token."""
    user_id = int(get_jwt_identity())
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "User not found"}), 401
    if int(get_jwt().get("sv") or 0) != user.session_version:
        return jsonify({"error": "The password was changed. Sign in again.", "reason_code": "SESSION_ENDED"}), 401
    return jsonify({"access_token": create_access_token(identity=str(user.id), additional_claims=_claims(user))})


@auth_bp.get("/me")
@jwt_required()
def me():
    """Return current authenticated user and organization."""
    user_id = int(get_jwt_identity())
    org_id = int(get_jwt()["org_id"])
    user = User.query.filter_by(id=user_id, organization_id=org_id).first()
    org = db.session.get(Organization, org_id)
    if not user or not org:
        return jsonify({"error": "Account not found"}), 404
    return jsonify({"user": user.to_dict(), "organization": org.to_dict(), "confirm_email": account_email.must_confirm(user)})
