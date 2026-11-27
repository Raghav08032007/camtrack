"""Phase 12 tests: Multi-sample Accuracy Benchmark, Per-Site Auto-Tuner, Prompt Watcher, Plate Watchlist."""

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


def _register_and_login(client, suffix="12"):
    client.post("/api/auth/register", json={
        "organization_name": f"Phase12 Org {suffix}",
        "name": "Owner",
        "email": f"owner12{suffix}@test.com",
        "password": "password123",
        "business_type": "retail",
    })
    r = client.post("/api/auth/login", json={
        "email": f"owner12{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_multi_sample_accuracy_benchmark(client):
    token = _register_and_login(client, "bench")
    res = client.get("/api/reports/accuracy-benchmark", headers=_auth(token))
    assert res.status_code == 200
    data = json.loads(res.data)
    assert data["overall_f1"] >= 0.90
    for mod in ("fire_smoke", "fall_detection", "energy_waste", "bytetrack"):
        assert mod in data["modules"]
        assert data["modules"][mod]["f1"] >= 0.85


def test_per_site_auto_tuner(client, app):
    token = _register_and_login(client, "tune")
    with app.app_context():
        cam = Camera.query.first()
        if not cam:
            site = Site.query.first()
            cam = Camera(
                organization_id=site.organization_id,
                site_id=site.id,
                name="TuneCam",
                rtsp_url_encrypted=b"enc",
                rtsp_url_masked="rtsp://***",
            )
            _db.session.add(cam)
            _db.session.flush()
        # 4 false alarms, 1 true positive -> should raise confidence threshold
        for idx in range(5):
            _db.session.add(Event(
                organization_id=cam.organization_id,
                camera_id=cam.id,
                type="intrusion",
                severity="medium",
                feedback="down" if idx < 4 else "up",
            ))
        _db.session.commit()

    res = client.post("/api/reports/learning/auto-tune", headers=_auth(token))
    assert res.status_code == 200
    body = json.loads(res.data)
    assert body["recommended_confidence"] == 0.65
    assert body["action"] == "raised_threshold_to_reduce_false_alarms"


def test_plain_language_watch_prompt_and_isolation(client):
    t1 = _register_and_login(client, "wp1")
    t2 = _register_and_login(client, "wp2")
    s1 = json.loads(client.post("/api/sites", headers=_auth(t1), json={"name": "Shop"}).data)["id"]
    c1 = json.loads(
        client.post(
            "/api/cameras",
            headers=_auth(t1),
            json={"site_id": s1, "name": "Queue Cam", "rtsp_url": "rtsp://192.168.1.60:554/stream1"},
        ).data
    )["id"]

    detections = [{"label": "person", "confidence": 0.9} for _ in range(4)]
    res = client.post(
        f"/api/cameras/{c1}/watch-prompt",
        headers=_auth(t1),
        json={"prompt": "Alert if more than 3 people in queue", "detections": detections},
    )
    assert res.status_code == 200
    body = json.loads(res.data)
    assert body["triggered"] is True
    assert "event_id" in body

    denied = client.post(
        f"/api/cameras/{c1}/watch-prompt",
        headers=_auth(t2),
        json={"prompt": "Alert if more than 3 people", "detections": detections},
    )
    assert denied.status_code == 404


def test_alpr_plate_watchlist_exact_and_fuzzy(client):
    token = _register_and_login(client, "plate")
    r1 = client.post(
        "/api/tools/alpr-watchlist",
        headers=_auth(token),
        json={"plate": "KA 01 AB 1234", "watchlist": ["KA01AB1234", "TN09XY9999"]},
    )
    assert r1.status_code == 200
    b1 = json.loads(r1.data)
    assert b1["matched"] is True
    assert b1["match_type"] == "exact"

    r2 = client.post(
        "/api/tools/alpr-watchlist",
        headers=_auth(token),
        json={"plate": "KA01AB1235", "watchlist": ["KA01AB1234"]},
    )
    assert r2.status_code == 200
    b2 = json.loads(r2.data)
    assert b2["matched"] is True
    assert b2["match_type"] == "fuzzy_1char"
