"""Phase 10B tests: RTSP Brand Presets, HLS Stream URL, EN/TA/HI Copilot, and OpenAPI Docs."""

import json
import tempfile

import pytest
from cryptography.fernet import Fernet

from backend.app import create_app
from backend.app.extensions import db as _db
from edge_core.copilot import answer_shop_question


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


def _register_and_login(client, suffix="10b"):
    client.post("/api/auth/register", json={
        "organization_name": f"Phase10B Org {suffix}",
        "name": "Owner",
        "email": f"owner10b{suffix}@test.com",
        "password": "password123",
        "business_type": "retail",
    })
    r = client.post("/api/auth/login", json={
        "email": f"owner10b{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_rtsp_presets_and_builder(client):
    token = _register_and_login(client, "rtsp")
    res = client.get("/api/cameras/rtsp-presets", headers=_auth(token))
    assert res.status_code == 200
    presets = json.loads(res.data)["presets"]
    ids = {p["id"] for p in presets}
    assert {"hikvision", "cpplus_dahua", "tapo", "ezviz", "android_ip_webcam", "mediamtx_demo"}.issubset(ids)

    built = client.post(
        "/api/cameras/rtsp-presets/build",
        headers=_auth(token),
        json={"preset_id": "hikvision", "ip": "192.168.1.50", "user": "admin", "password": "secret", "channel": "2"},
    )
    assert built.status_code == 200
    body = json.loads(built.data)
    assert body["rtsp_url"] == "rtsp://admin:secret@192.168.1.50:554/Streaming/Channels/201"
    assert "secret" not in body["masked_url"]


def test_camera_stream_url_and_isolation(client):
    t1 = _register_and_login(client, "hls1")
    t2 = _register_and_login(client, "hls2")

    s1 = json.loads(client.post("/api/sites", headers=_auth(t1), json={"name": "Shop1"}).data)["id"]
    c1 = json.loads(
        client.post(
            "/api/cameras",
            headers=_auth(t1),
            json={"site_id": s1, "name": "Counter Cam", "rtsp_url": "rtsp://192.168.1.10:554/stream1"},
        ).data
    )["id"]

    ok = client.get(f"/api/cameras/{c1}/stream-url", headers=_auth(t1))
    assert ok.status_code == 200
    data = json.loads(ok.data)
    # Phase 3: live view polls the newest frame (HLS was never wired to a camera, so it is no longer offered)
    assert data["live_frame_url"] == f"/api/cameras/{c1}/live/frame"
    assert data["snapshot_url"] == f"/api/cameras/{c1}/snapshot"

    # Cross-org must be blocked
    denied = client.get(f"/api/cameras/{c1}/stream-url", headers=_auth(t2))
    assert denied.status_code == 404


def test_multilingual_copilot_accuracy_samples():
    sample_events = [
        {"type": "intrusion", "severity": "high", "camera_name": "Main Door", "summary": "After-hours intrusion detected"},
        {"type": "queue_walkaway", "severity": "medium", "camera_name": "Billing Counter", "summary": "Long queue walkaway at counter"},
        {"type": "fire_detected", "severity": "high", "camera_name": "Kitchen", "summary": "Fire & smoke alert"},
        {"type": "ppe_missing", "severity": "high", "camera_name": "Workshop", "summary": "Worker without helmet"},
    ]

    queries_and_expected = [
        ("Show intrusion alerts", "en", "intrusion"),
        ("Any fire in kitchen?", "en", "fire_detected"),
        ("What happened today?", "en", None),
        ("இன்று என்ன நடந்தது?", "ta", None),
        ("திருட்டு எச்சரிக்கை உள்ளதா?", "ta", "intrusion"),
        ("கவுண்டர் கூட்டம் எப்படி?", "ta", "queue_walkaway"),
        ("आज क्या हुआ?", "hi", None),
        ("चोरी की घटना दिखाओ", "hi", "intrusion"),
        ("आग लगी क्या?", "hi", "fire_detected"),
        ("काउंटर पर भीड़ है क्या?", "hi", "queue_walkaway"),
    ]

    for query, expected_lang, expected_type in queries_and_expected:
        res = answer_shop_question(query, sample_events)
        assert res["language"] == expected_lang
        assert len(res["matched_events"]) >= 1
        if expected_type:
            assert any(e["type"] == expected_type for e in res["matched_events"])


def test_openapi_spec_and_swagger_ui(client):
    spec_res = client.get("/api/openapi.json")
    assert spec_res.status_code == 200
    spec = json.loads(spec_res.data)
    assert spec["openapi"] == "3.0.3"
    assert "/api/auth/login" in spec["paths"]
    assert "/api/cameras/rtsp-presets" in spec["paths"]

    docs_res = client.get("/api/docs")
    assert docs_res.status_code == 200
    assert b"SwaggerUIBundle" in docs_res.data
