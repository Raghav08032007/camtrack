"""Phase 18 tests: Restaurant & Cloud Kitchen Complete Pack (Monitoring, Summary, Packing Proof, Turnover, Waste)."""

import json
import tempfile

import pytest
from cryptography.fernet import Fernet

from backend.app import create_app
from backend.app.extensions import db as _db
from tests.fixtures import synthetic_frames as sf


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


def _register_and_login(client, suffix="18"):
    client.post("/api/auth/register", json={
        "organization_name": f"CloudKitchen {suffix}",
        "name": "Owner",
        "email": f"rest18{suffix}@test.com",
        "password": "password123",
        "business_type": "restaurant",
    })
    r = client.post("/api/auth/login", json={
        "email": f"rest18{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_restaurant_complete_workflows_and_isolation(client):
    t1 = _register_and_login(client, "r1")
    t2 = _register_and_login(client, "r2")

    s1 = json.loads(client.post("/api/sites", headers=_auth(t1), json={"name": "Kitchen 1"}).data)["id"]
    c1 = json.loads(client.post("/api/cameras", headers=_auth(t1), json={"site_id": s1, "name": "Packing Pass", "rtsp_url": "rtsp://192.168.1.120:554/s1"}).data)["id"]

    # 1. Table turnaround
    tt = json.loads(client.post(f"/api/cameras/{c1}/table-turnaround", headers=_auth(t1), json={"dining_minutes": [30, 35], "reset_minutes": [3, 9]}).data)
    assert tt["tables_served"] == 2
    assert tt["slow_resets"] == 1
    assert "event_id" in tt

    # 2. Waste monitor
    wm = json.loads(client.post(f"/api/cameras/{c1}/waste-monitor", headers=_auth(t1), json={"image_b64": sf.to_b64(sf.cluttered_bin_frame())}).data)
    assert wm["waste_overflow"] is True
    assert "event_id" in wm

    # 3. Packing proof
    pp = client.post(f"/api/cameras/{c1}/packing-proof", headers=_auth(t1), json={"order_id": "ZOM-7712", "platform": "Zomato", "items_count": 4})
    assert pp.status_code == 201
    assert json.loads(pp.data)["order_id"] == "ZOM-7712"

    # 4. Restaurant Command Center + EN/TA/HI summary
    for lang in ("en", "ta", "hi"):
        cc = client.get(f"/api/restaurant/command-center?lang={lang}", headers=_auth(t1))
        assert cc.status_code == 200
        body = json.loads(cc.data)
        assert body["packing_proofs"] == 1
        assert body["slow_table_resets"] == 1
        assert body["waste_alerts"] == 1
        assert len(body["whatsapp_summary"]) > 10

    # Cross-org isolation
    assert client.post(f"/api/cameras/{c1}/packing-proof", headers=_auth(t2), json={"order_id": "X"}).status_code == 404
