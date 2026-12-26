"""Authentication routes: register org+owner, login, refresh, me."""

from flask import Blueprint, jsonify, request
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    get_jwt,
    get_jwt_identity,
    jwt_required,
)
from werkzeug.security import check_password_hash, generate_password_hash

from backend.app.extensions import db
from backend.app.models import AuditLog, Organization, Site, User

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _tokens_for(user: User) -> dict[str, str]:
    claims = {"org_id": user.organization_id, "role": user.role}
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

    if User.query.filter_by(email=email).first():
        return jsonify({"error": "Email already registered"}), 409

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

    return jsonify(
        {
            **_tokens_for(user),
            "user": user.to_dict(),
            "organization": org.to_dict(),
        }
    ), 201


@auth_bp.post("/login")
def login():
    """Authenticate user and return JWT access + refresh tokens."""
    payload = request.get_json(silent=True) or {}
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""

    user = User.query.filter_by(email=email).first()
    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({"error": "Invalid email or password"}), 401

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
    claims = {"org_id": user.organization_id, "role": user.role}
    return jsonify({"access_token": create_access_token(identity=str(user.id), additional_claims=claims)})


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
    return jsonify({"user": user.to_dict(), "organization": org.to_dict()})
