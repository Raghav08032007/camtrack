"""Phase 19 tests: All 20 Pain-Point-Solving Features tested with multiple samples & org isolation."""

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


def _register_and_login(client, suffix="19"):
    client.post("/api/auth/register", json={
        "organization_name": f"Pack20 Org {suffix}",
        "name": "Owner",
        "email": f"pack20_{suffix}@test.com",
        "password": "password123",
        "business_type": "restaurant",
    })
    r = client.post("/api/auth/login", json={
        "email": f"pack20_{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_kitchen_and_safety_features_1_to_10(client):
    h = _auth(_register_and_login(client, "a"))

    # 1. Ticket aging
    r1 = json.loads(client.post("/api/pack20/kitchen/ticket-aging", headers=h, json={"orders": [{"order_id": "O1", "wait_seconds": 360}, {"order_id": "O2", "wait_seconds": 90}]}).data)
    assert r1["aged_orders_count"] == 1

    # 2. Tamper seal
    r2 = json.loads(client.post("/api/pack20/kitchen/tamper-seal", headers=h, json={"orders_sealed": [True, True, False]}).data)
    assert r2["unsealed_count"] == 1

    # 3. Spill check
    r3_pos = json.loads(client.post("/api/pack20/safety/spill-check", headers=h, json={"simulate_spill": True}).data)
    r3_neg = json.loads(client.post("/api/pack20/safety/spill-check", headers=h, json={"simulate_spill": False}).data)
    assert r3_pos["spill_detected"] is True
    assert r3_neg["spill_detected"] is False

    # 4. Pest after-hours
    r4 = json.loads(client.post("/api/pack20/kitchen/pest-after-hours", headers=h, json={"after_hours": True, "blobs": [{"area_ratio": 0.004, "y_center": 0.85}]}).data)
    assert r4["pest_alert"] is True

    # 5. Gas bank
    r5 = json.loads(client.post("/api/pack20/safety/gas-bank-check", headers=h, json={"after_hours_access": True, "haze_detected": False}).data)
    assert r5["alert_triggered"] is True

    # 6. Closing checklist
    r6 = json.loads(client.post("/api/pack20/kitchen/closing-checklist", headers=h, json={"shutter_closed": True, "stove_off": True, "lights_off": False, "floor_clear": True}).data)
    assert r6["closing_score"] == 75

    # 7. Till audit
    r7 = json.loads(client.post("/api/pack20/pos/till-audit", headers=h, json={"expected_rupees": 5000, "counted_rupees": 4500}).data)
    assert r7["discrepancy_flagged"] is True

    # 8. VIP greeter
    r8 = json.loads(client.post("/api/pack20/cx/vip-greeter", headers=h, json={"identifier": "KA01VIP1", "vip_list": ["KA01VIP1"]}).data)
    assert r8["is_vip"] is True

    # 9. Washroom cadence
    r9 = json.loads(client.post("/api/pack20/cx/washroom-cadence", headers=h, json={"visits_since_clean": 18}).data)
    assert r9["cleaning_due"] is True

    # 10. Hood smoke
    r10 = json.loads(client.post("/api/pack20/kitchen/hood-smoke", headers=h, json={"simulate_smoke": True}).data)
    assert r10["hood_smoke_alert"] is True


def test_cross_business_pain_points_11_to_20(client):
    h1 = _auth(_register_and_login(client, "b1"))
    h2 = _auth(_register_and_login(client, "b2"))

    # 11. Angle shift
    r11 = json.loads(client.post("/api/pack20/health/angle-shift", headers=h1, json={"simulate_tamper": True}).data)
    assert r11["angle_shifted_or_tampered"] is True

    # 12. Night IR grade
    r12 = json.loads(client.post("/api/pack20/health/night-ir-grade", headers=h1, json={"simulate_too_dark": True}).data)
    assert r12["night_score"] < 50

    # 13. Camera certification check
    r13 = json.loads(client.post("/api/pack20/compliance/camera-cert-check", headers=h1, json={"brand": "CP Plus", "stqc_certified": False, "firmware_updated": True}).data)
    assert r13["india_2026_compliant"] is False

    # 14. Credential vault status
    r14 = json.loads(client.get("/api/pack20/compliance/credential-vault-status", headers=h1).data)
    assert r14["owner_controlled"] is True

    # 15. Alert deduplicator
    r15 = json.loads(client.post("/api/pack20/alerts/deduplicate", headers=h1, json={
        "alerts": [
            {"camera_id": 1, "type": "intrusion", "confidence": 0.9, "ts": 100},
            {"camera_id": 1, "type": "intrusion", "confidence": 0.8, "ts": 110},
            {"camera_id": 1, "type": "intrusion", "confidence": 0.2, "ts": 200},
        ],
        "cooldown_seconds": 60,
        "min_confidence": 0.45,
    }).data)
    assert r15["kept_count"] == 1
    assert r15["suppressed_count"] == 2

    # 16. Action playbook
    r16 = json.loads(client.post("/api/pack20/ops/action-playbook", headers=h1, json={"event_type": "fire_detected"}).data)
    assert len(r16["next_actions"]) == 3

    # 17. ROI payback
    r17 = json.loads(client.get("/api/pack20/reports/roi-payback", headers=h1).data)
    assert "payback_months" in r17

    # 18. Claim dossier
    r18 = json.loads(client.post("/api/pack20/reports/claim-dossier", headers=h1, json={"title": "Theft Claim"}).data)
    assert r18["dpdp_compliant"] is True

    # 19. Shift highlights
    assert client.get("/api/pack20/reports/shift-highlights", headers=h1).status_code == 200

    # 20. Zero-lock-in export (scoped to org)
    exp = json.loads(client.get("/api/pack20/compliance/data-export", headers=h2).data)
    assert exp["zero_lock_in"] is True
    assert "Pack20 Org b2" in exp["organization"]["name"]
