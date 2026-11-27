"""Phase 19B tests: 10 Additional Major Pain-Point Features (#21-#30)."""

import json
import tempfile

import pytest
from cryptography.fernet import Fernet

from backend.app import create_app
from backend.app.extensions import db as _db


@pytest.fixture()
def app():
    key = Fernet.generate_key().decode()
    with tempfile.TemporaryDirectory() as tmp_dir:
        cfg = {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "FERNET_KEY": key,
            "JWT_SECRET_KEY": "camtrack-dev-jwt-secret-key-at-least-32-bytes",
            "ENABLE_SCHEDULER": False,
            "STORAGE_DIR": tmp_dir,
        }
        application = create_app(cfg)
        with application.app_context():
            _db.create_all()
            yield application


@pytest.fixture()
def client(app):
    return app.test_client()


def _auth_header(client, suffix="19b"):
    client.post("/api/auth/register", json={
        "organization_name": f"Extra10 Org {suffix}",
        "name": "Owner",
        "email": f"extra10_{suffix}@test.com",
        "password": "password123",
        "business_type": "retail",
    })
    r = client.post("/api/auth/login", json={
        "email": f"extra10_{suffix}@test.com",
        "password": "password123",
    })
    return {"Authorization": f"Bearer {json.loads(r.data)['access_token']}"}


def test_10_additional_pain_point_features(client):
    h = _auth_header(client, "x1")

    # 21. Retention estimate
    r21 = json.loads(client.post("/api/pack20/infra/retention-estimate", headers=h, json={"cameras": 4, "retention_days": 30}).data)
    assert r21["total_storage_gb"] > 0

    # 22. Blind-spot audit
    r22 = json.loads(client.post("/api/pack20/health/blind-spot-audit", headers=h, json={"covered_zones": ["entrance", "billing_counter"]}).data)
    assert "cash_drawer" in r22["missing_critical_zones"]

    # 23. Shift signoff
    r23 = client.post("/api/pack20/ops/shift-signoff", headers=h, json={"manager_name": "Arun", "notes": "All clear"})
    assert r23.status_code == 201
    assert json.loads(r23.data)["signed_off"] is True

    # 24. Recurring patterns
    assert client.get("/api/pack20/reports/recurring-patterns", headers=h).status_code == 200

    # 25. Staff onboarding card (EN/TA/HI)
    for lang in ("en", "ta", "hi"):
        r25 = json.loads(client.get(f"/api/pack20/compliance/staff-onboarding-card?lang={lang}", headers=h).data)
        assert r25["language"] == lang

    # 26. AMC check
    r26 = json.loads(client.post("/api/pack20/ops/amc-check", headers=h, json={"days_remaining": 10}).data)
    assert r26["renewal_due"] is True

    # 27. Offline resilience
    r27 = json.loads(client.get("/api/pack20/infra/offline-resilience", headers=h).data)
    assert r27["sqlite_retry_queue_enabled"] is True

    # 28. Energy schedule optimizer
    r28 = json.loads(client.post("/api/pack20/energy/schedule-optimizer", headers=h, json={"hourly_occupancy": {"0": 0, "1": 0, "10": 12}}).data)
    assert len(r28["recommended_off_hours"]) >= 2

    # 29. Visitor pass QR
    r29 = client.post("/api/pack20/ops/visitor-pass", headers=h, json={"visitor_name": "Milk Supplier", "valid_hours": 4})
    assert r29.status_code == 201
    assert json.loads(r29.data)["pass_code"].startswith("VP-")

    # 30. Executive scorecard
    r30 = json.loads(client.get("/api/pack20/reports/executive-scorecard", headers=h).data)
    assert r30["security_posture"] == "strong"
