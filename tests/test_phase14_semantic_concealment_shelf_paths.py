"""Phase 14 tests: Semantic Vector Search, Concealment Gesture, Shelf-Gap Detection, Anonymized Paths."""

from datetime import datetime, timedelta, timezone
import json
import tempfile

import pytest
from cryptography.fernet import Fernet

from backend.app import create_app
from backend.app.extensions import db as _db
from backend.app.models import Camera, Event
from edge_core.retail_vision import detect_concealment_gesture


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


def _register_and_login(client, suffix="14"):
    client.post("/api/auth/register", json={
        "organization_name": f"Phase14 Org {suffix}",
        "name": "Owner",
        "email": f"owner14{suffix}@test.com",
        "password": "password123",
        "business_type": "retail",
    })
    r = client.post("/api/auth/login", json={
        "email": f"owner14{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_semantic_vector_search_ranks_relevant_events(client, app):
    token = _register_and_login(client, "sem")
    s1 = json.loads(client.post("/api/sites", headers=_auth(token), json={"name": "Store"}).data)["id"]
    c1 = json.loads(client.post("/api/cameras", headers=_auth(token), json={"site_id": s1, "name": "Billing Counter", "rtsp_url": "rtsp://192.168.1.81:554/s1"}).data)["id"]

    with app.app_context():
        cam = _db.session.get(Camera, c1)
        _db.session.add_all([
            Event(organization_id=cam.organization_id, camera_id=c1, type="pos_cash_mismatch", severity="high", meta_json={"note": "cash drawer opened without bill"}),
            Event(organization_id=cam.organization_id, camera_id=c1, type="energy_waste", severity="low", meta_json={"note": "lights on"}),
        ])
        _db.session.commit()

    res = client.post(
        "/api/copilot/semantic-search",
        headers=_auth(token),
        json={"query": "register theft or billing cash issue", "top_k": 5},
    )
    assert res.status_code == 200
    results = json.loads(res.data)["results"]
    assert len(results) >= 1
    assert results[0]["type"] == "pos_cash_mismatch"
    assert results[0]["semantic_score"] > 0


def test_concealment_gesture_and_shelf_gap_api(client):
    normal = detect_concealment_gesture([
        {"hand_x": 0.2, "hand_y": 0.4, "bag_or_pocket_x": 0.5, "bag_or_pocket_y": 0.55},
        {"hand_x": 0.22, "hand_y": 0.42, "bag_or_pocket_x": 0.5, "bag_or_pocket_y": 0.55},
    ])
    assert normal["concealment_detected"] is False

    t1 = _register_and_login(client, "ret1")
    t2 = _register_and_login(client, "ret2")
    s1 = json.loads(client.post("/api/sites", headers=_auth(t1), json={"name": "Mart"}).data)["id"]
    c1 = json.loads(client.post("/api/cameras", headers=_auth(t1), json={"site_id": s1, "name": "Aisle 1", "rtsp_url": "rtsp://192.168.1.82:554/s1"}).data)["id"]

    c_res = client.post(f"/api/cameras/{c1}/concealment-check", headers=_auth(t1), json={"simulate_concealment": True})
    assert c_res.status_code == 200
    assert json.loads(c_res.data)["concealment_detected"] is True

    sg_res = client.post(f"/api/cameras/{c1}/shelf-gap", headers=_auth(t1), json={"simulate_empty_shelf": True})
    assert sg_res.status_code == 200
    sg_body = json.loads(sg_res.data)
    assert sg_body["restock_needed"] is True
    assert sg_body["empty_slots_pct"] >= 25.0

    # Cross-org isolation
    assert client.post(f"/api/cameras/{c1}/shelf-gap", headers=_auth(t2), json={"simulate_empty_shelf": True}).status_code == 404


def test_multi_camera_anonymized_visitor_paths(client, app):
    token = _register_and_login(client, "path")
    s1 = json.loads(client.post("/api/sites", headers=_auth(token), json={"name": "Flagship"}).data)["id"]
    c1 = json.loads(client.post("/api/cameras", headers=_auth(token), json={"site_id": s1, "name": "Entrance", "rtsp_url": "rtsp://192.168.1.83:554/s1"}).data)["id"]
    c2 = json.loads(client.post("/api/cameras", headers=_auth(token), json={"site_id": s1, "name": "Aisle 2", "rtsp_url": "rtsp://192.168.1.84:554/s1"}).data)["id"]
    c3 = json.loads(client.post("/api/cameras", headers=_auth(token), json={"site_id": s1, "name": "Billing", "rtsp_url": "rtsp://192.168.1.85:554/s1"}).data)["id"]

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with app.app_context():
        cam1 = _db.session.get(Camera, c1)
        _db.session.add_all([
            Event(organization_id=cam1.organization_id, camera_id=c1, type="person", severity="low", occurred_at=now - timedelta(minutes=10)),
            Event(organization_id=cam1.organization_id, camera_id=c2, type="person", severity="low", occurred_at=now - timedelta(minutes=8)),
            Event(organization_id=cam1.organization_id, camera_id=c3, type="person", severity="low", occurred_at=now - timedelta(minutes=6)),
        ])
        _db.session.commit()

    res = client.get(f"/api/reports/visitor-paths?site_id={s1}&hours=24", headers=_auth(token))
    assert res.status_code == 200
    body = json.loads(res.data)
    assert body["paths_count"] >= 1
    assert "Entrance -> Aisle 2 -> Billing" in body["sample_paths"][0]
