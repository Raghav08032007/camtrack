"""Step 1: Foundation & Security Tests (JWT prod guard, Cloud AI opt-in + audit log, rate limit, headers, pyotp)."""

import os
import pytest
from cryptography.fernet import Fernet


def test_production_startup_requires_strong_jwt_secret(monkeypatch):
    from backend.app import create_app

    monkeypatch.setenv("FLASK_ENV", "production")
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        create_app({
            "TESTING": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "FERNET_KEY": Fernet.generate_key().decode(),
            "JWT_SECRET_KEY": "dev-insecure-jwt-key-change-me-32bytes-minimum!",
            "ENABLE_SCHEDULER": False,
        })


def test_cloud_ai_opt_in_default_off_and_audit_logged():
    from backend.app import create_app
    from backend.app.models import AuditLog

    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "JWT_SECRET_KEY": "step1-test-jwt-secret-key-at-least-32-bytes!",
        "FERNET_KEY": Fernet.generate_key().decode(),
        "ENABLE_SCHEDULER": False,
    })
    c = app.test_client()
    reg = c.post("/api/auth/register", json={
        "organization_name": "Sec Org",
        "name": "Owner",
        "email": "sec@camtrack.local",
        "password": "password123",
    })
    assert reg.status_code == 201
    hdr = {"Authorization": f"Bearer {reg.get_json()['access_token']}"}

    # Off by default -> 403
    r_blocked = c.post("/api/vision/gemini-copilot", json={"question": "Status?"}, headers=hdr)
    assert r_blocked.status_code == 403
    assert r_blocked.get_json()["reason_code"] == "CLOUD_AI_OPT_IN_REQUIRED"

    # Opt in -> allowed + audit logged
    r_opt = c.patch("/api/org/cloud-ai-opt-in", json={"cloud_ai_opt_in": True}, headers=hdr)
    assert r_opt.status_code == 200
    assert r_opt.get_json()["cloud_ai_opt_in"] is True

    r_ok = c.post("/api/vision/gemini-copilot", json={"question": "Status?"}, headers=hdr)
    assert r_ok.status_code == 200

    with app.app_context():
        egress = AuditLog.query.filter_by(action="cloud_ai_frame_egress").first()
        assert egress is not None


def test_rate_limiting_and_security_headers():
    from backend.app import create_app

    app = create_app({
        "TESTING": True,
        "RATE_LIMIT_ENABLED": True,
        "RATE_LIMIT_MAX_REQUESTS": 2,
        "RATE_LIMIT_WINDOW_SEC": 60.0,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "JWT_SECRET_KEY": "step1-rate-limit-secret-key-at-least-32-bytes!",
        "FERNET_KEY": Fernet.generate_key().decode(),
        "ENABLE_SCHEDULER": False,
    })
    c = app.test_client()

    r1 = c.post("/api/auth/login", json={"email": "a@b.com", "password": "wrong"})
    assert r1.headers.get("X-Content-Type-Options") == "nosniff"
    assert r1.headers.get("X-Frame-Options") == "DENY"
    assert "Content-Security-Policy" in r1.headers
    assert "Permissions-Policy" in r1.headers

    c.post("/api/auth/login", json={"email": "a@b.com", "password": "wrong"})
    r3 = c.post("/api/auth/login", json={"email": "a@b.com", "password": "wrong"})
    assert r3.status_code == 429
    assert r3.get_json()["reason_code"] == "RATE_LIMITED"


def test_pyotp_available():
    import pyotp
    secret = pyotp.random_base32()
    totp = pyotp.TOTP(secret)
    assert totp.verify(totp.now()) is True
