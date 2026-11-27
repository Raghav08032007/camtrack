"""Phase 13 tests: Multi-Cam Sync Replay, Active Deterrence, Panic Mode, and Audio Events."""

import json
import tempfile

import pytest
from cryptography.fernet import Fernet

from backend.app import create_app
from backend.app.extensions import db as _db
from backend.app.models import Camera, Event, Site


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


def _register_and_login(client, suffix="13"):
    client.post("/api/auth/register", json={
        "organization_name": f"Phase13 Org {suffix}",
        "name": "Owner",
        "email": f"owner13{suffix}@test.com",
        "password": "password123",
        "business_type": "retail",
    })
    r = client.post("/api/auth/login", json={
        "email": f"owner13{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_multi_cam_sync_replay_and_isolation(client, app):
    t1 = _register_and_login(client, "sync1")
    t2 = _register_and_login(client, "sync2")

    s1 = json.loads(client.post("/api/sites", headers=_auth(t1), json={"name": "Branch A"}).data)["id"]
    c1 = json.loads(client.post("/api/cameras", headers=_auth(t1), json={"site_id": s1, "name": "Cam 1", "rtsp_url": "rtsp://192.168.1.71:554/s1"}).data)["id"]
    c2 = json.loads(client.post("/api/cameras", headers=_auth(t1), json={"site_id": s1, "name": "Cam 2", "rtsp_url": "rtsp://192.168.1.72:554/s1"}).data)["id"]

    with app.app_context():
        cam1 = _db.session.get(Camera, c1)
        e1 = Event(organization_id=cam1.organization_id, camera_id=c1, type="intrusion", severity="high")
        e2 = Event(organization_id=cam1.organization_id, camera_id=c2, type="motion", severity="low")
        _db.session.add_all([e1, e2])
        _db.session.commit()
        e1_id = e1.id

    res = client.get(f"/api/events/{e1_id}/sync-replay?window_seconds=120", headers=_auth(t1))
    assert res.status_code == 200
    body = json.loads(res.data)
    assert len(body["camera_streams"]) == 2
    assert any(s["is_anchor"] for s in body["camera_streams"])

    # Cross-org isolation
    denied = client.get(f"/api/events/{e1_id}/sync-replay", headers=_auth(t2))
    assert denied.status_code == 404


def test_active_deterrence_and_panic_mode(client):
    token = _register_and_login(client, "det")
    s1 = json.loads(client.post("/api/sites", headers=_auth(token), json={"name": "Vault"}).data)["id"]
    c1 = json.loads(client.post("/api/cameras", headers=_auth(token), json={"site_id": s1, "name": "Gate Cam", "rtsp_url": "rtsp://192.168.1.73:554/s1"}).data)["id"]

    d_res = client.post(
        f"/api/cameras/{c1}/deterrence",
        headers=_auth(token),
        json={"action": "talk_down", "message": "Please step back from counter"},
    )
    assert d_res.status_code == 200
    d_body = json.loads(d_res.data)
    assert d_body["action"] == "talk_down"
    assert "event_id" in d_body

    p_res = client.post(
        "/api/panic",
        headers=_auth(token),
        json={"camera_id": c1, "note": "Emergency at front register"},
    )
    assert p_res.status_code == 201
    p_body = json.loads(p_res.data)
    assert p_body["panic_active"] is True
    assert p_body["case"]["priority"] == "high"
    assert p_body["event_id"] is not None


def test_audio_event_classification_samples(client):
    token = _register_and_login(client, "aud")
    s1 = json.loads(client.post("/api/sites", headers=_auth(token), json={"name": "Jewellery"}).data)["id"]
    c1 = json.loads(client.post("/api/cameras", headers=_auth(token), json={"site_id": s1, "name": "Showroom", "rtsp_url": "rtsp://192.168.1.74:554/s1"}).data)["id"]

    for sim_type, expected_detected in [("glass_break", True), ("alarm_siren", True), ("scream_shout", True), ("normal", False)]:
        r = client.post(
            f"/api/cameras/{c1}/audio-check",
            headers=_auth(token),
            json={"simulate_type": sim_type},
        )
        assert r.status_code == 200
        data = json.loads(r.data)
        assert data["detected"] is expected_detected
        if expected_detected:
            assert data["event_type"] == sim_type
