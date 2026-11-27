"""Phase 18B tests: Restaurant FSSAI Audit, Rush-Hour Staffing, Cold-Storage Door & Isolation."""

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


def _register_and_login(client, suffix="18b"):
    client.post("/api/auth/register", json={
        "organization_name": f"Bistro {suffix}",
        "name": "Owner",
        "email": f"rest18b{suffix}@test.com",
        "password": "password123",
        "business_type": "restaurant",
    })
    r = client.post("/api/auth/login", json={
        "email": f"rest18b{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_restaurant_rush_hour_cold_storage_and_fssai_audit(client):
    t1 = _register_and_login(client, "b1")
    t2 = _register_and_login(client, "b2")
    s1 = json.loads(client.post("/api/sites", headers=_auth(t1), json={"name": "Kitchen"}).data)["id"]
    c1 = json.loads(client.post("/api/cameras", headers=_auth(t1), json={"site_id": s1, "name": "Freezer", "rtsp_url": "rtsp://192.168.1.125:554/s1"}).data)["id"]

    # 1. Rush-hour understaffed vs balanced
    rh1 = json.loads(client.post(f"/api/cameras/{c1}/rush-hour-check", headers=_auth(t1), json={"waiting_load": 12, "active_staff": 2}).data)
    assert rh1["understaffed"] is True
    assert "event_id" in rh1

    rh2 = json.loads(client.post(f"/api/cameras/{c1}/rush-hour-check", headers=_auth(t1), json={"waiting_load": 4, "active_staff": 3}).data)
    assert rh2["understaffed"] is False

    # 2. Cold storage door open > 120s
    cs = json.loads(client.post(f"/api/cameras/{c1}/cold-storage-check", headers=_auth(t1), json={"door_open_seconds": 180, "after_hours": False}).data)
    assert cs["alert_triggered"] is True
    assert "event_id" in cs

    # 3. FSSAI Audit reflects cold-storage alert
    aud = client.get("/api/restaurant/fssai-audit", headers=_auth(t1))
    assert aud.status_code == 200
    body = json.loads(aud.data)
    assert body["checks"]["cold_storage_alerts"] == 1
    assert body["fssai_compliance_score"] == 80

    # Cross-org isolation
    assert client.post(f"/api/cameras/{c1}/cold-storage-check", headers=_auth(t2), json={"door_open_seconds": 180}).status_code == 404
