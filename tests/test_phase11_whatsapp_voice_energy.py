"""Phase 11 tests: WhatsApp Camera Bot, EN/TA/HI Shift Voice Notes, and Energy-Saving Alerts."""

import json
import tempfile

import numpy as np
import pytest
from cryptography.fernet import Fernet

from backend.app import create_app
from backend.app.extensions import db as _db
from edge_core.energy import analyze_energy_waste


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


def _register_and_login(client, suffix="11"):
    client.post("/api/auth/register", json={
        "organization_name": f"Phase11 Org {suffix}",
        "name": "Owner",
        "email": f"owner11{suffix}@test.com",
        "password": "password123",
        "business_type": "retail",
    })
    r = client.post("/api/auth/login", json={
        "email": f"owner11{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_whatsapp_camera_bot_commands(client):
    token = _register_and_login(client, "bot")
    s1 = json.loads(client.post("/api/sites", headers=_auth(token), json={"name": "Main"}).data)["id"]
    client.post(
        "/api/cameras",
        headers=_auth(token),
        json={"site_id": s1, "name": "Cash Counter", "rtsp_url": "rtsp://192.168.1.40:554/stream1"},
    )

    r1 = client.post("/api/integrations/whatsapp-bot", headers=_auth(token), json={"command": "counter now"})
    assert r1.status_code == 200
    b1 = json.loads(r1.data)
    assert b1["intent"] == "snapshot"
    assert "/snapshot" in b1["snapshot_url"]

    r2 = client.post("/api/integrations/whatsapp-bot", headers=_auth(token), json={"command": "health"})
    assert r2.status_code == 200
    assert json.loads(r2.data)["intent"] == "health"

    r3 = client.post("/api/integrations/whatsapp-bot", headers=_auth(token), json={"command": "இன்று report"})
    assert r3.status_code == 200
    assert json.loads(r3.data)["intent"] == "report"


def test_shift_voice_note_multilingual_and_wav(client):
    token = _register_and_login(client, "voice")
    for lang in ("en", "ta", "hi"):
        res = client.get(f"/api/reports/voice-note?lang={lang}", headers=_auth(token))
        assert res.status_code == 200
        data = json.loads(res.data)
        assert data["language"] == lang
        assert len(data["script"]) > 10

    wav_res = client.get("/api/reports/voice-note?lang=en&format=wav", headers=_auth(token))
    assert wav_res.status_code == 200
    assert wav_res.mimetype == "audio/wav"
    assert wav_res.data[:4] == b"RIFF"


def test_energy_saving_alerts_and_isolation(client):
    bright_frame = np.full((120, 160, 3), 210, dtype=np.uint8)
    waste = analyze_energy_waste(bright_frame, people_count=0, hours_idle=2.0)
    assert waste["energy_waste_detected"] is True
    assert waste["estimated_wasted_rupees"] > 0

    occupied = analyze_energy_waste(bright_frame, people_count=3, hours_idle=2.0)
    assert occupied["energy_waste_detected"] is False

    t1 = _register_and_login(client, "en1")
    t2 = _register_and_login(client, "en2")
    s1 = json.loads(client.post("/api/sites", headers=_auth(t1), json={"name": "Store"}).data)["id"]
    c1 = json.loads(
        client.post(
            "/api/cameras",
            headers=_auth(t1),
            json={"site_id": s1, "name": "Aisle 2", "rtsp_url": "rtsp://192.168.1.45:554/stream1"},
        ).data
    )["id"]

    r = client.post(
        f"/api/cameras/{c1}/energy-check",
        headers=_auth(t1),
        json={"simulate_waste": True, "people_count": 0, "hours_idle": 2.0},
    )
    assert r.status_code == 200
    body = json.loads(r.data)
    assert body["energy_waste_detected"] is True
    assert "event_id" in body

    # Cross-org isolation
    denied = client.post(
        f"/api/cameras/{c1}/energy-check",
        headers=_auth(t2),
        json={"simulate_waste": True},
    )
    assert denied.status_code == 404
