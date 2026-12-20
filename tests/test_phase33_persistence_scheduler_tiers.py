"""Phase 33: DB Persistence, Automated Background Watch Job, Shift CSV Export & Tier Enforcement Tests."""

import pytest
from cryptography.fernet import Fernet


@pytest.fixture
def app_and_client():
    from backend.app import create_app

    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "JWT_SECRET_KEY": "phase33-test-secret-key-at-least-32-bytes!",
        "FERNET_KEY": Fernet.generate_key().decode(),
        "ENABLE_SCHEDULER": False,
    })
    return app, app.test_client()


def test_owner_watch_db_persistence_and_background_job(app_and_client):
    app, client = app_and_client
    from backend.app.models import OwnerActivityNote, OwnerWatchRule
    from backend.app.scheduler import evaluate_owner_watches_job

    # 1. Create persistent watch rule
    r = client.post("/api/owner-watch/watches", json={
        "vertical": "restaurant",
        "owner_prompt": "Alert if customer waits at table >5 min",
        "camera_name": "Dining Cam 1",
        "zone_name": "Table 3",
    })
    assert r.status_code == 201
    watch_id = r.get_json()["watch_id"]

    with app.app_context():
        assert OwnerWatchRule.query.filter_by(watch_id=watch_id).count() == 1

    # Offline/unknown cameras must never cause synthetic alerts.
    assert evaluate_owner_watches_job(app) == 0
    with app.app_context():
        assert OwnerActivityNote.query.filter_by(watch_id=watch_id).count() == 0


def test_shift_efficiency_csv_export(app_and_client):
    _, client = app_and_client
    res = client.get("/api/efficiency/shift/restaurant/export-csv?n_workers=6&shift=evening")
    assert res.status_code == 200
    assert "text/csv" in res.content_type
    text = res.data.decode("utf-8")
    assert "vertical,shift,worker_id,role,efficiency_score,grade" in text
    assert "restaurant,evening,W001" in text


def test_subscription_tier_camera_limit_enforcement(app_and_client):
    _, client = app_and_client

    # Register org + user
    reg = client.post("/api/auth/register", json={
        "organization_name": "Tier Test Org",
        "name": "Owner",
        "email": "tier@camtrack.local",
        "password": "password123",
    })
    assert reg.status_code == 201
    hdr = {"Authorization": f"Bearer {reg.get_json()['access_token']}"}
    site_id = client.post("/api/sites", json={"name": "Main Site"}, headers=hdr).get_json()["id"]

    # Downgrade to freemium (1 camera max)
    t_res = client.patch("/api/verticals/tier", json={"tier": "freemium"}, headers=hdr)
    assert t_res.status_code == 200
    assert t_res.get_json()["subscription_tier"] == "freemium"

    # 1st camera succeeds
    c1 = client.post("/api/cameras", json={"name": "Cam 1", "rtsp_url": "rtsp://127.0.0.1:8554/c1", "site_id": site_id}, headers=hdr)
    assert c1.status_code == 201

    # 2nd camera blocked with 403 TIER_CAMERA_LIMIT
    c2 = client.post("/api/cameras", json={"name": "Cam 2", "rtsp_url": "rtsp://127.0.0.1:8554/c2", "site_id": site_id}, headers=hdr)
    assert c2.status_code == 403
    assert c2.get_json()["reason_code"] == "TIER_CAMERA_LIMIT"

    # Upgrade to starter (4 cameras max) -> 2nd camera succeeds
    t_up = client.patch("/api/verticals/tier", json={"tier": "starter"}, headers=hdr)
    assert t_up.status_code == 200
    c2_ok = client.post("/api/cameras", json={"name": "Cam 2", "rtsp_url": "rtsp://127.0.0.1:8554/c2", "site_id": site_id}, headers=hdr)
    assert c2_ok.status_code == 201
