"""Phase 17B tests: Retail Cash-Drawer Open Without Bill & Isolation."""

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


def _register_and_login(client, suffix="17b"):
    client.post("/api/auth/register", json={
        "organization_name": f"Retail {suffix}",
        "name": "Owner",
        "email": f"retail17b{suffix}@test.com",
        "password": "password123",
        "business_type": "retail",
    })
    r = client.post("/api/auth/login", json={
        "email": f"retail17b{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_cash_drawer_without_bill_check_and_isolation(client):
    t1 = _register_and_login(client, "cd1")
    t2 = _register_and_login(client, "cd2")
    s1 = json.loads(client.post("/api/sites", headers=_auth(t1), json={"name": "Main"}).data)["id"]
    c1 = json.loads(client.post("/api/cameras", headers=_auth(t1), json={"site_id": s1, "name": "Counter", "rtsp_url": "rtsp://192.168.1.99:554/s1"}).data)["id"]

    # Drawer opened WITHOUT matching bill -> alert triggered
    r1 = client.post(
        f"/api/cameras/{c1}/cash-drawer-check",
        headers=_auth(t1),
        json={"drawer_opened": True, "has_matching_bill": False, "estimated_rupees": 750},
    )
    assert r1.status_code == 200
    b1 = json.loads(r1.data)
    assert b1["alert_triggered"] is True
    assert b1["estimated_rupees_at_risk"] == 750
    assert b1["event_id"] is not None

    # Drawer opened WITH matching bill -> no alert
    r2 = client.post(
        f"/api/cameras/{c1}/cash-drawer-check",
        headers=_auth(t1),
        json={"drawer_opened": True, "has_matching_bill": True},
    )
    assert json.loads(r2.data)["alert_triggered"] is False

    # Cross-org isolation
    assert client.post(f"/api/cameras/{c1}/cash-drawer-check", headers=_auth(t2), json={"drawer_opened": True}).status_code == 404
