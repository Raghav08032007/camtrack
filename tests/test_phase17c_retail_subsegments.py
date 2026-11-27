"""Phase 17C tests: Complete Retail Sub-Segment Features (Opening SLA, Dwell, Delivery, Pharmacy, Jewellery, WhatsApp P&L)."""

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


def _register_and_login(client, suffix="17c"):
    client.post("/api/auth/register", json={
        "organization_name": f"Retail Plus {suffix}",
        "name": "Owner",
        "email": f"retail17c{suffix}@test.com",
        "password": "password123",
        "business_type": "retail",
    })
    r = client.post("/api/auth/login", json={
        "email": f"retail17c{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_retail_subsegment_workflows_and_isolation(client):
    t1 = _register_and_login(client, "sub1")
    t2 = _register_and_login(client, "sub2")

    s1 = json.loads(client.post("/api/sites", headers=_auth(t1), json={"name": "Flagship"}).data)["id"]
    c1 = json.loads(client.post("/api/cameras", headers=_auth(t1), json={"site_id": s1, "name": "Counter", "rtsp_url": "rtsp://192.168.1.110:554/s1"}).data)["id"]

    # 1. Opening SLA (late by 25 mins)
    op_late = json.loads(client.post(f"/api/cameras/{c1}/opening-check", headers=_auth(t1), json={"actual_open_minute": 565, "scheduled_open_minute": 540, "staff_present": 1}).data)
    assert op_late["late"] is True
    assert "event_id" in op_late

    op_ok = json.loads(client.post(f"/api/cameras/{c1}/opening-check", headers=_auth(t1), json={"actual_open_minute": 542, "scheduled_open_minute": 540, "staff_present": 2}).data)
    assert op_ok["verdict"] == "on_time"

    # 2. Aisle dwell
    dw = json.loads(client.post(f"/api/cameras/{c1}/dwell-check", headers=_auth(t1), json={"dwell_seconds": [15, 60, 90], "purchased_count": 1}).data)
    assert dw["high_interest_visitors"] == 2
    assert dw["conversion_pct"] == 33.3

    # 3. Vendor delivery crate shortage
    dl = json.loads(client.post(f"/api/cameras/{c1}/delivery-count", headers=_auth(t1), json={"counted_crates": 8, "expected_crates": 10, "unit_value_rupees": 500}).data)
    assert dl["short_delivery_dispute"] is True
    assert dl["dispute_value_rupees"] == 1000.0

    # 4. Pharmacy Schedule-H breach
    ph = json.loads(client.post(f"/api/cameras/{c1}/restricted-cabinet", headers=_auth(t1), json={"cabinet_opened": True, "pharmacist_present": False}).data)
    assert ph["schedule_h_breach"] is True

    # 5. Jewellery unattended tray + vault dual control
    jw = json.loads(client.post(f"/api/cameras/{c1}/jewellery-security", headers=_auth(t1), json={"tray_on_counter": True, "unattended_seconds": 45, "staff_count": 0, "vault_opened": True}).data)
    assert set(jw["alerts"]) == {"unattended_jewellery_tray", "vault_dual_control_breach"}

    # 6. WhatsApp Morning P&L Leak Card in EN / TA / HI
    for lang in ("en", "ta", "hi"):
        card_res = client.get(f"/api/retail/whatsapp-pnl-card?lang={lang}", headers=_auth(t1))
        assert card_res.status_code == 200
        assert json.loads(card_res.data)["language"] == lang

    # Cross-org isolation
    assert client.post(f"/api/cameras/{c1}/jewellery-security", headers=_auth(t2), json={"tray_on_counter": True}).status_code == 404
