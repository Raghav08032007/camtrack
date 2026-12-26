"""Phase 11 tests: WhatsApp Camera Bot, EN/TA/HI Shift Voice Notes, and Energy-Saving Alerts."""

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
        assert "leakage" not in data["script"].lower() and "लीकेज" not in data["script"]
        assert "இழப்பு" not in data["script"]  # no invented money-loss score in any language

    # No text-to-speech engine: say so instead of returning a chime dressed up as a voice note
    wav_res = client.get("/api/reports/voice-note?lang=en&format=wav", headers=_auth(token))
    assert wav_res.status_code == 501 and json.loads(wav_res.data)["reason_code"] == "TTS_NOT_AVAILABLE"


