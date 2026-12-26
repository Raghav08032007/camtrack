"""Phase 10C tests: ByteTrack occlusion recovery, Baseline Anomaly, Fall Detection, Rider & Kitchen SOP."""

import json
import tempfile

import pytest
from cryptography.fernet import Fernet

from backend.app import create_app
from backend.app.extensions import db as _db
from edge_core.anomaly import detect_baseline_anomalies
from edge_core.bytetrack import ByteTracker
from edge_core.fall_detection import analyse_fall_from_boxes
from edge_core.hospitality import analyze_rider_handover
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


def _register_and_login(client, suffix="10c"):
    client.post("/api/auth/register", json={
        "organization_name": f"Phase10C Org {suffix}",
        "name": "Owner",
        "email": f"owner10c{suffix}@test.com",
        "password": "password123",
        "business_type": "restaurant",
    })
    r = client.post("/api/auth/login", json={
        "email": f"owner10c{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_bytetrack_keeps_id_across_low_confidence_occlusion():
    tracker = ByteTracker(high_thresh=0.5, low_thresh=0.15, iou_thresh=0.2, track_buffer=10)

    # Frame 1: high-confidence detection
    f1 = tracker.update([{"label": "person", "confidence": 0.9, "bbox": [0.1, 0.1, 0.3, 0.5]}])
    assert len(f1) == 1
    tid = f1[0]["track_id"]

    # Frame 2: partially occluded (confidence drops to 0.25)
    f2 = tracker.update([{"label": "person", "confidence": 0.25, "bbox": [0.12, 0.1, 0.32, 0.5]}])
    assert len(f2) == 1
    assert f2[0]["track_id"] == tid

    # Frame 3: full confidence returns
    f3 = tracker.update([{"label": "person", "confidence": 0.88, "bbox": [0.14, 0.1, 0.34, 0.5]}])
    assert len(f3) == 1
    assert f3[0]["track_id"] == tid


def test_baseline_anomaly_detection_samples_and_api(client):
    baseline = {h: [2.0, 3.0, 2.0, 3.0, 2.0] for h in range(24)}
    current = {h: 2.0 for h in range(24)}
    current[2] = 6.0   # 2 AM quiet-hour spike
    current[14] = 15.0  # 2 PM activity spike

    res = detect_baseline_anomalies(baseline, current, quiet_hours=(22, 6), z_threshold=2.0)
    assert res["status"] == "alert"
    types = {a["type"] for a in res["anomalies"]}
    assert "after_hours_spike" in types
    assert "activity_spike" in types

    token = _register_and_login(client, "anom")
    api_res = client.get("/api/reports/anomaly", headers=_auth(token))
    assert api_res.status_code == 200
    body = json.loads(api_res.data)
    assert body["status"] in ("normal", "alert")


def test_fall_detection_samples_and_api(client):
    # Upright person (w=0.15, h=0.45 -> ratio 0.33) -> no fall
    upright = analyse_fall_from_boxes([{"bbox": [0.4, 0.2, 0.55, 0.65]}])
    assert upright["fall_detected"] is False

    # Fallen person (w=0.5, h=0.18 -> ratio 2.78) -> fall detected
    fallen = analyse_fall_from_boxes([{"bbox": [0.2, 0.6, 0.7, 0.78]}])
    assert fallen["fall_detected"] is True
    assert fallen["severity"] == "high"

    token = _register_and_login(client, "fall")
    s1 = json.loads(client.post("/api/sites", headers=_auth(token), json={"name": "Clinic"}).data)["id"]
    c1 = json.loads(
        client.post(
            "/api/cameras",
            headers=_auth(token),
            json={"site_id": s1, "name": "Ward Cam", "rtsp_url": "rtsp://192.168.1.20:554/stream1"},
        ).data
    )["id"]

    api_res = client.post(
        f"/api/cameras/{c1}/fall-check",
        headers=_auth(token),
        json={"image_b64": sf.to_b64(sf.fallen_person_frame())},
    )
    assert api_res.status_code == 200
    data = json.loads(api_res.data)
    assert data["fall_detected"] is True
    assert "event_id" in data


def test_rider_handover_and_kitchen_hygiene_api(client):
    stats = analyze_rider_handover([90, 120, 240], sla_seconds=180.0)
    assert stats["rider_count"] == 3
    assert stats["sla_breaches"] == 1
    assert stats["status"] == "alert"
    empty = analyze_rider_handover([], sla_seconds=180.0)
    assert empty["status"] == "no_data" and empty["sla_compliance_pct"] is None  # never 100% from no data

    t1 = _register_and_login(client, "kit1")
    t2 = _register_and_login(client, "kit2")
    s1 = json.loads(client.post("/api/sites", headers=_auth(t1), json={"name": "CloudKitchen"}).data)["id"]
    c1 = json.loads(
        client.post(
            "/api/cameras",
            headers=_auth(t1),
            json={"site_id": s1, "name": "Kitchen Cam", "rtsp_url": "rtsp://192.168.1.30:554/stream1"},
        ).data
    )["id"]

    res = client.post(
        f"/api/cameras/{c1}/kitchen-check",
        headers=_auth(t1),
        json={"image_b64": sf.to_b64(sf.kitchen_hygiene_frame()), "rider_wait_seconds": [80, 110, 210]},
    )
    assert res.status_code == 200
    body = json.loads(res.data)
    assert body["rider_handover"]["sla_breaches"] == 1
    pic = body["kitchen_picture"]
    assert "hygiene_score" not in pic and "verdict" not in pic and pic["validated"] is False
    assert isinstance(pic["lighting_ok"], bool) and 0.0 <= pic["blue_pixels_pct"] <= 100.0

    # Cross-org isolation check
    denied = client.post(
        f"/api/cameras/{c1}/kitchen-check",
        headers=_auth(t2),
        json={"image_b64": sf.to_b64(sf.kitchen_hygiene_frame())},
    )
    assert denied.status_code == 404
