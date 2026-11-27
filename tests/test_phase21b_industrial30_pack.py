"""Phase 21B tests: All 30 Major Industrial, Factory, Workshop & Warehouse Features."""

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
        "organization_name": "Titan Manufacturing",
        "name": "Director",
        "email": "titan30@test.com",
        "password": "password123",
        "business_type": "factory",
    })
    r = client.post("/api/auth/login", json={"email": "titan30@test.com", "password": "password123"})
    return {"Authorization": f"Bearer {json.loads(r.data)['access_token']}"}


def test_all_30_industrial_features_end_to_end(client):
    h = _auth(client)

    # 1-8 Worker Safety & PPE
    assert json.loads(client.post("/api/industrial30/safety/hardhat", headers=h, json={"workers": 10, "compliant": 9}).data)["alert_triggered"] is True
    assert json.loads(client.post("/api/industrial30/safety/eye-shield", headers=h, json={"sparks_detected": True, "shield_worn": False}).data)["eye_safety_breach"] is True
    assert json.loads(client.post("/api/industrial30/safety/lone-worker", headers=h, json={"workers_present": 1, "immobile_seconds": 120}).data)["lone_worker_alert"] is True
    assert json.loads(client.post("/api/industrial30/safety/hv-zone", headers=h, json={"authorized_badge": False, "person_inside": True}).data)["hv_zone_breach"] is True
    assert json.loads(client.post("/api/industrial30/safety/chemical-spill", headers=h, json={"puddle_area_pct": 5.0}).data)["chemical_spill"] is True
    assert json.loads(client.post("/api/industrial30/safety/confined-space", headers=h, json={"workers_at_tank": 1, "entry_active": True}).data)["buddy_system_violation"] is True
    assert json.loads(client.post("/api/industrial30/safety/crane-zone", headers=h, json={"crane_active": True, "persons_under_load": 2}).data)["crane_exclusion_breach"] is True
    assert json.loads(client.post("/api/industrial30/safety/heavy-lift", headers=h, json={"back_bend_deg": 55, "load_kg": 20}).data)["unsafe_lift_alert"] is True

    # 9-15 Production, Machines & Quality
    assert json.loads(client.post("/api/industrial30/prod/cycle-time", headers=h, json={"actual_sec": 45, "target_sec": 30}).data)["bottleneck_detected"] is True
    assert json.loads(client.post("/api/industrial30/prod/conveyor-jam", headers=h, json={"stopped_seconds": 40, "scheduled_running": True}).data)["conveyor_jam_alert"] is True
    assert json.loads(client.post("/api/industrial30/prod/shift-headcount", headers=h, json={"expected_workers": 20, "counted_workers": 18}).data)["shortage_alert"] is True
    assert json.loads(client.post("/api/industrial30/prod/oee", headers=h, json={"availability_pct": 90, "performance_pct": 90, "quality_pct": 95}).data)["oee_pct"] == 77.0
    assert json.loads(client.post("/api/industrial30/prod/tool-crib", headers=h, json={"tools_checked_out": 10, "tools_returned": 8}).data)["unreturned_tools"] == 2
    assert json.loads(client.post("/api/industrial30/prod/label-check", headers=h, json={"packages_total": 100, "packages_labeled": 97}).data)["missing_labels"] == 3
    assert json.loads(client.post("/api/industrial30/prod/scrap-bin", headers=h, json={"fill_pct": 90, "after_hours_access": False}).data)["alert_triggered"] is True

    # 16-22 Warehouse, Dock & Logistics
    assert json.loads(client.post("/api/industrial30/wh/pallet-tilt", headers=h, json={"tilt_deg": 10, "stack_levels": 3}).data)["pallet_unsafe"] is True
    assert json.loads(client.post("/api/industrial30/wh/cold-bay", headers=h, json={"open_seconds": 150}).data)["seal_breach"] is True
    assert json.loads(client.post("/api/industrial30/wh/weighbridge", headers=h, json={"expected_kg": 10000, "actual_kg": 9800}).data)["mismatch_alert"] is True
    assert json.loads(client.post("/api/industrial30/wh/night-gate", headers=h, json={"after_hours": True, "scheduled_truck": False}).data)["unscheduled_entry_alert"] is True
    assert json.loads(client.post("/api/industrial30/wh/dispatch-count", headers=h, json={"counted_cartons": 48, "challan_cartons": 50}).data)["discrepancy"] == -2
    assert json.loads(client.post("/api/industrial30/wh/staging-congestion", headers=h, json={"occupied_pct": 85}).data)["congested"] is True
    assert json.loads(client.post("/api/industrial30/wh/hazmat-spacing", headers=h, json={"min_gap_cm": 35}).data)["spacing_violation"] is True

    # 23-30 Summaries, Highlights & Compliance
    assert client.get("/api/industrial30/summary/plant-scorecard", headers=h).status_code == 200
    assert client.get("/api/industrial30/summary/highlights", headers=h).status_code == 200
    assert client.get("/api/industrial30/summary/downtime-breakdown", headers=h).status_code == 200
    assert client.get("/api/industrial30/summary/plant-leaderboard", headers=h).status_code == 200
    assert json.loads(client.get("/api/industrial30/summary/iso45001-audit", headers=h).data)["audit_ready"] is True
    assert json.loads(client.post("/api/industrial30/ops/contractor-induction", headers=h, json={"contractors_on_site": 5, "inducted_count": 4}).data)["compliant"] is False
    assert json.loads(client.post("/api/industrial30/ops/compressor-check", headers=h, json={"temp_c": 70, "smoke_detected": False}).data)["alert_triggered"] is True
    for lang in ("en", "ta", "hi"):
        assert json.loads(client.get(f"/api/industrial30/summary/morning-brief?lang={lang}", headers=h).data)["language"] == lang
