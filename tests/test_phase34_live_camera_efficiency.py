"""Phase 34: Live ONNX Workforce Frame Analysis & Camera-Linked Watch Job Tests."""

import base64
import cv2
import numpy as np
import pytest
from cryptography.fernet import Fernet


@pytest.fixture
def app_and_client():
    from backend.app import create_app

    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "JWT_SECRET_KEY": "phase34-test-secret-key-at-least-32-bytes!",
        "FERNET_KEY": Fernet.generate_key().decode(),
        "ENABLE_SCHEDULER": False,
    })
    return app, app.test_client()


def test_live_workforce_frame_onnx_and_detections_override(app_and_client):
    _, client = app_and_client
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", frame)
    assert ok
    b64 = base64.b64encode(buf.tobytes()).decode("ascii")

    # 1. Real ONNX pipeline call
    r1 = client.post("/api/efficiency/live-frame/industrial", json={"image_b64": b64, "owner_prompt": "Check PPE"})
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["vertical"] == "industrial"
    assert 0 <= d1["live_efficiency_score"] <= 100
    assert d1["prompt_evaluation"] is not None

    # 2. Detections override with PPE alert deduction
    r2 = client.post("/api/efficiency/live-frame/industrial", json={
        "image_b64": b64,
        "owner_prompt": "Check hardhat PPE",
        "detections": [
            {"label": "person", "class_name": "person", "confidence": 0.92, "bbox": [0.1, 0.1, 0.3, 0.7]},
            {"label": "hardhat_off", "class_name": "hardhat_off", "confidence": 0.89, "bbox": [0.15, 0.1, 0.25, 0.2]},
        ],
    })
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert d2["labor_detected"] >= 1
    assert len(d2["alerts"]) == 1
    assert d2["live_efficiency_score"] < 92.0


def test_camera_linked_owner_watch_job_emits_event(app_and_client):
    app, client = app_and_client
    from backend.app.models import Event
    from backend.app.scheduler import evaluate_owner_watches_job

    reg = client.post("/api/auth/register", json={
        "organization_name": "Cam Watch Org",
        "name": "Owner",
        "email": "camwatch@camtrack.local",
        "password": "password123",
    })
    assert reg.status_code == 201
    hdr = {"Authorization": f"Bearer {reg.get_json()['access_token']}"}
    site_id = client.post("/api/sites", json={"name": "Site 1"}, headers=hdr).get_json()["id"]
    client.post("/api/cameras", json={"name": "Kitchen Cam", "rtsp_url": "rtsp://127.0.0.1:59999/dead", "site_id": site_id}, headers=hdr)

    w = client.post("/api/owner-watch/watches", json={
        "vertical": "restaurant",
        "owner_prompt": "Alert if table unattended >5 min",
        "camera_name": "Kitchen Cam",
        "zone_name": "Table 2",
    }, headers=hdr)
    assert w.status_code == 201

    noted = evaluate_owner_watches_job(app)
    assert noted >= 1

    with app.app_context():
        ev = Event.query.filter_by(type="owner_watch_alert").first()
        assert ev is not None
        assert ev.meta_json.get("watch_id") is not None
