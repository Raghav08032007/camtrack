"""Phase 22B tests: All 30 Major Features for Business #4 (Clinics, Schools, Societies, Petrol, Salons, Hotels)."""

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
        "organization_name": "Metro Services Group",
        "name": "Director",
        "email": "svc30@test.com",
        "password": "password123",
        "business_type": "clinic",
    })
    r = client.post("/api/auth/login", json={"email": "svc30@test.com", "password": "password123"})
    return {"Authorization": f"Bearer {json.loads(r.data)['access_token']}"}


def test_all_30_business4_features_end_to_end(client):
    h = _auth(client)

    # 1-5 Clinics
    assert json.loads(client.post("/api/services30/clinic/triage-crowd", headers=h, json={"patients": 14, "capacity": 10}).data)["overcrowded"] is True
    assert json.loads(client.post("/api/services30/clinic/icu-access", headers=h, json={"authorized_badge": False, "entered": True}).data)["icu_breach"] is True
    assert json.loads(client.post("/api/services30/clinic/corridor-clear", headers=h, json={"blocked_pct": 25}).data)["corridor_blocked"] is True
    assert json.loads(client.post("/api/services30/clinic/ambulance-bay", headers=h, json={"parked_non_ambulance": 1}).data)["bay_obstructed"] is True
    assert json.loads(client.post("/api/services30/clinic/hygiene-check", headers=h, json={"mask_pct": 95, "sanitizer_used": True}).data)["hygiene_pass"] is True

    # 6-10 Schools
    assert json.loads(client.post("/api/services30/school/perimeter-jump", headers=h, json={"fence_zone_crossed": True, "after_hours": True}).data)["perimeter_breach"] is True
    assert json.loads(client.post("/api/services30/school/bus-boarding", headers=h, json={"boarded": 28, "expected": 30}).data)["missing_students"] == 2
    assert json.loads(client.post("/api/services30/school/lab-access", headers=h, json={"unlocked_after_hours": True, "persons": 1}).data)["lab_breach"] is True
    assert json.loads(client.post("/api/services30/school/hostel-curfew", headers=h, json={"late_entries": 2}).data)["alert_triggered"] is True
    assert json.loads(client.post("/api/services30/school/crowd-spike", headers=h, json={"density_count": 25}).data)["crowd_spike_alert"] is True

    # 11-15 Societies
    assert json.loads(client.post("/api/services30/society/guard-presence", headers=h, json={"guard_present": False, "night_shift": True}).data)["guard_missing_alert"] is True
    assert json.loads(client.post("/api/services30/society/terrace-motion", headers=h, json={"after_hours": True, "motion_detected": True}).data)["terrace_alert"] is True
    assert json.loads(client.post("/api/services30/society/ev-parking", headers=h, json={"parked_minutes": 150}).data)["overstay_alert"] is True
    assert json.loads(client.post("/api/services30/society/delivery-hold", headers=h, json={"wait_minutes": 20}).data)["hold_exceeded"] is True
    assert json.loads(client.post("/api/services30/society/common-area", headers=h, json={"lights_on_empty": True}).data)["action_needed"] is True

    # 16-20 Petrol Pumps
    assert json.loads(client.post("/api/services30/petrol/tanker-safety", headers=h, json={"cones_placed": True, "grounding_cable_attached": False}).data)["tanker_safe"] is False
    assert json.loads(client.post("/api/services30/petrol/cash-cabin", headers=h, json={"night_locked": True, "staff_count": 1}).data)["cabin_secure"] is True
    assert json.loads(client.post("/api/services30/petrol/dispenser-tamper", headers=h, json={"after_hours": True, "person_at_nozzle": True}).data)["tamper_alert"] is True
    assert json.loads(client.post("/api/services30/petrol/air-bay-queue", headers=h, json={"waiting_vehicles": 5}).data)["queue_congested"] is True
    assert json.loads(client.post("/api/services30/petrol/test-drive-log", headers=h, json={"vehicle_exited": True, "gate_pass_logged": False}).data)["unlogged_exit_alert"] is True

    # 21-25 Salons, Gyms & Coaching
    assert json.loads(client.post("/api/services30/salon/equipment-bottleneck", headers=h, json={"waiters_count": 4}).data)["bottleneck"] is True
    assert json.loads(client.post("/api/services30/salon/staff-coverage", headers=h, json={"clients": 12, "staff": 2}).data)["understaffed"] is True
    assert json.loads(client.post("/api/services30/salon/locker-watch", headers=h, json={"unattended_bag_min": 15}).data)["locker_alert"] is True
    assert json.loads(client.post("/api/services30/salon/class-occupancy", headers=h, json={"present": 40, "capacity": 50}).data)["occupancy_pct"] == 80.0
    assert json.loads(client.post("/api/services30/salon/station-reset", headers=h, json={"reset_minutes": 8}).data)["slow_reset"] is True

    # 26-30 Hotels & Summaries
    assert json.loads(client.post("/api/services30/hotel/pool-safety", headers=h, json={"night_closed": True, "person_in_pool_zone": True}).data)["pool_safety_alert"] is True
    assert json.loads(client.post("/api/services30/hotel/corridor-cart", headers=h, json={"blocked_minutes": 25}).data)["corridor_blocked"] is True
    assert json.loads(client.post("/api/services30/hotel/valet-wait", headers=h, json={"wait_minutes": 10}).data)["slow_valet"] is True
    assert client.get("/api/services30/summary/highlights", headers=h).status_code == 200
    for lang in ("en", "ta", "hi"):
        assert json.loads(client.get(f"/api/services30/summary/morning-brief?lang={lang}", headers=h).data)["language"] == lang
