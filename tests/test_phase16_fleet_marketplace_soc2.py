"""Phase 16 tests: Fleet & Dashcam Safety, Detection-Pack Marketplace & Credits, SOC 2 / ISO 27001 Readiness."""

import json
import os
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


def _register_and_login(client, suffix="16"):
    client.post("/api/auth/register", json={
        "organization_name": f"Phase16 Org {suffix}",
        "name": "Owner",
        "email": f"owner16{suffix}@test.com",
        "password": "password123",
        "business_type": "warehouse",
    })
    r = client.post("/api/auth/login", json={
        "email": f"owner16{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_fleet_dashcam_safety(client):
    token = _register_and_login(client, "fleet")
    s1 = json.loads(client.post("/api/sites", headers=_auth(token), json={"name": "Depot"}).data)["id"]
    client.post("/api/cameras", headers=_auth(token), json={"site_id": s1, "name": "Truck-01 Dash", "rtsp_url": "rtsp://192.168.1.95:554/s1"})

    r = client.post(
        "/api/fleet/telematics",
        headers=_auth(token),
        json={"vehicle_id": "KA01-TRK-99", "speed_kmh": 95, "speed_limit_kmh": 80, "harsh_brake_g": 0.6, "distracted_driver": True},
    )
    assert r.status_code == 200
    body = json.loads(r.data)
    assert set(body["violations"]) == {"overspeed", "harsh_braking", "distracted_driving"}
    assert body["safety_score"] == 25
    assert body["event_id"] is not None


def test_marketplace_packs_credits_and_soc2_readiness(client):
    token = _register_and_login(client, "mkt")

    m_res = client.get("/api/marketplace/packs", headers=_auth(token))
    assert m_res.status_code == 200
    m_body = json.loads(m_res.data)
    assert len(m_body["packs"]) >= 5
    assert all(p["license"] == "Apache-2.0" for p in m_body["packs"])

    c_res = client.post(
        "/api/marketplace/credits/consume",
        headers=_auth(token),
        json={"pack_id": "yolox_person_vehicle", "units": 3},
    )
    assert c_res.status_code == 200

    soc_res = client.get("/api/enterprise/compliance-readiness", headers=_auth(token))
    assert soc_res.status_code == 200
    soc_body = json.loads(soc_res.data)
    assert soc_body["readiness_pct"] >= 80.0
    assert soc_body["controls_total"] == 7


def test_pwa_manifest_and_edge_installer_files_exist():
    assert os.path.isfile("frontend/public/manifest.webmanifest")
    assert os.path.isfile("scripts/install_edge.ps1")
