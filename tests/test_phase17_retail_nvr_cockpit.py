"""Phase 17 tests: Retail Command Center & 1-Click NVR Multi-Channel Importer."""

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


def _register_and_login(client, suffix="17"):
    client.post("/api/auth/register", json={
        "organization_name": f"Retail Chain {suffix}",
        "name": "Owner",
        "email": f"retail17{suffix}@test.com",
        "password": "password123",
        "business_type": "retail",
    })
    r = client.post("/api/auth/login", json={
        "email": f"retail17{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_nvr_multi_channel_import_and_retail_cockpit(client):
    t1 = _register_and_login(client, "r1")
    t2 = _register_and_login(client, "r2")

    # 1-click import of 4 Hikvision NVR channels with Retail zones
    imp = client.post(
        "/api/cameras/nvr-import",
        headers=_auth(t1),
        json={"preset_id": "hikvision", "ip": "192.168.1.108", "user": "admin", "password": "pw", "channels": 4},
    )
    assert imp.status_code == 201
    imp_body = json.loads(imp.data)
    assert imp_body["imported_count"] == 4
    cam1_id = imp_body["cameras"][0]["id"]

    # Trigger retail checks on channel 1
    client.post(f"/api/cameras/{cam1_id}/queue-check", headers=_auth(t1), json={"simulate_queue": True})
    client.post(f"/api/cameras/{cam1_id}/concealment-check", headers=_auth(t1), json={"simulate_concealment": True})
    client.post(f"/api/cameras/{cam1_id}/shelf-gap", headers=_auth(t1), json={"simulate_empty_shelf": True})

    # Retail Command Center reflects all metrics
    cc = client.get("/api/retail/command-center", headers=_auth(t1))
    assert cc.status_code == 200
    data = json.loads(cc.data)
    assert data["cameras_total"] == 4
    assert data["concealment_alerts"] >= 1
    assert data["shelf_restock_alerts"] >= 1
    assert data["estimated_total_leak_rupees"] > 0
    assert len(data["recommended_actions"]) >= 1

    # Org 2 must see 0 cameras
    cc2 = client.get("/api/retail/command-center", headers=_auth(t2))
    assert json.loads(cc2.data)["cameras_total"] == 0
