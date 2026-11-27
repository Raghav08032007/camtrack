"""Phase 22 tests: Clinics, Schools, Societies, Petrol Pumps, Salons/Gyms & Hotels."""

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


def _auth(client):
    client.post("/api/auth/register", json={
        "organization_name": "Multi-Service Group",
        "name": "Admin",
        "email": "services22@test.com",
        "password": "password123",
        "business_type": "clinic",
    })
    r = client.post("/api/auth/login", json={"email": "services22@test.com", "password": "password123"})
    return {"Authorization": f"Bearer {json.loads(r.data)['access_token']}"}


def test_all_6_service_verticals_end_to_end(client):
    h = _auth(client)

    assert json.loads(client.post("/api/services/clinic/wait-check", headers=h, json={"waiting_patients": 14, "avg_wait_minutes": 25}).data)["long_wait_alert"] is True
    assert json.loads(client.post("/api/services/school/curfew-check", headers=h, json={"after_curfew_entries": 2}).data)["curfew_alert"] is True
    assert json.loads(client.post("/api/services/society/gate-tailgating", headers=h, json={"vehicles_passed": 4, "barrier_opens": 2}).data)["tailgating_count"] == 2
    assert json.loads(client.post("/api/services/petrol/forecourt-check", headers=h, json={"vehicle_exited_without_bill": True}).data)["drive_off_theft"] is True
    assert json.loads(client.post("/api/services/salon/empty-hour-map", headers=h, json={"hourly_occupancy_pct": {"11": 10, "18": 90}}).data)["empty_hours_count"] == 1
    assert json.loads(client.post("/api/services/hotel/lobby-check", headers=h, json={"checkin_wait_minutes": 12, "fire_exit_blocked": True}).data)["fire_exit_blocked"] is True

    for sector in ("clinic", "school", "society", "petrol_pump", "salon_gym", "hotel"):
        res = client.get(f"/api/services/command-center?sector={sector}&lang=ta", headers=h)
        assert res.status_code == 200
        assert json.loads(res.data)["sector"] == sector
