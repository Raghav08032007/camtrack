"""Phase 21 tests: Factories, Workshops & Warehouses Complete Pack."""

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


def _auth(client, suffix="21"):
    client.post("/api/auth/register", json={
        "organization_name": f"Apex Plant {suffix}",
        "name": "Plant Head",
        "email": f"plant{suffix}@test.com",
        "password": "password123",
        "business_type": "factory",
    })
    r = client.post("/api/auth/login", json={"email": f"plant{suffix}@test.com", "password": "password123"})
    return {"Authorization": f"Bearer {json.loads(r.data)['access_token']}"}


def test_industrial_factory_and_warehouse_pack(client):
    h1 = _auth(client, "f1")
    h2 = _auth(client, "f2")
    s1 = json.loads(client.post("/api/sites", headers=h1, json={"name": "Unit 1"}).data)["id"]
    c1 = json.loads(client.post("/api/cameras", headers=h1, json={"site_id": s1, "name": "Bay 1", "rtsp_url": "rtsp://192.168.1.140:554/s1"}).data)["id"]

    # 1. PPE Audit
    ppe = json.loads(client.post("/api/industrial/ppe-audit", headers=h1, json={"camera_id": c1, "workers_checked": 10, "helmet_ok": 8, "vest_ok": 7, "gloves_ok": 6}).data)
    assert ppe["ppe_compliance_pct"] == 70.0
    assert "event_id" in ppe

    # 2. Machine downtime
    dt = json.loads(client.post("/api/industrial/machine-downtime", headers=h1, json={"camera_id": c1, "idle_minutes": 60, "cost_per_idle_hour_rupees": 2000}).data)
    assert dt["estimated_downtime_rupees"] == 2000.0
    assert dt["alert_triggered"] is True

    # 3. Forklift proximity
    fk = json.loads(client.post("/api/industrial/forklift-proximity", headers=h1, json={"camera_id": c1, "forklift_xy": [0.5, 0.5], "pedestrians_xy": [[0.54, 0.52]]}).data)
    assert fk["near_miss_detected"] is True

    # 4. Dock detention
    dk = json.loads(client.post("/api/industrial/dock-detention", headers=h1, json={"camera_id": c1, "truck_wait_minutes": [30, 105]}).data)
    assert dk["detention_breaches"] == 1
    assert dk["detention_rupees"] == 800.0

    # 5. Fire exit check
    fe = json.loads(client.post("/api/industrial/fire-exit-check", headers=h1, json={"camera_id": c1, "obstruction_pct": 25.0}).data)
    assert fe["fire_exit_blocked"] is True

    # 6. Command center & Safety audit pack
    for lang in ("en", "ta", "hi"):
        cc = json.loads(client.get(f"/api/industrial/command-center?lang={lang}", headers=h1).data)
        assert cc["ppe_violations"] >= 1
        assert cc["forklift_near_misses"] >= 1
        assert cc["fire_exit_blocked"] >= 1
    aud = json.loads(client.get("/api/industrial/safety-audit-pack", headers=h1).data)
    assert aud["verdict"] == "ACTION_REQUIRED" and aud["high_risk_events"] >= 1
    assert "safety_audit_score" not in aud  # no invented score

    # A new plant with no events gets no verdict at all, not a reassuring "PASS"
    fresh = json.loads(client.get("/api/industrial/safety-audit-pack", headers=h2).data)
    assert fresh["events_checked"] == 0 and fresh["verdict"] is None and fresh["high_risk_events"] == 0

    # Org 2 isolation
    cc2 = json.loads(client.get("/api/industrial/command-center", headers=h2).data)
    assert cc2["ppe_violations"] == 0
