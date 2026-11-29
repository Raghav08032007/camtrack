"""Phase 23: Business 5 (Smart Farming & Agri-Ops) — 40 Pain-Point Features Tests."""

import tempfile

import pytest
from cryptography.fernet import Fernet

from backend.app import create_app


@pytest.fixture()
def client():
    key = Fernet.generate_key().decode()
    with tempfile.TemporaryDirectory() as tmp_dir:
        app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "FERNET_KEY": key,
            "JWT_SECRET_KEY": "test-jwt-secret-key-at-least-32-bytes",
            "STORAGE_DIR": tmp_dir,
            "ENABLE_SCHEDULER": False,
        })
        with app.test_client() as c:
            yield c


def test_farming40_command_center_and_all_40_features(client):
    reg = client.post(
        "/api/auth/register",
        json={
            "organization_name": "Green Valley Farm",
            "name": "Farm Owner",
            "email": "farm@camtrack.local",
            "password": "password123",
            "business_type": "farming",
        },
    )
    assert reg.status_code == 201
    token = reg.get_json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    r_cc = client.get("/api/farming40/command-center?lang=ta", headers=headers)
    assert r_cc.status_code == 200
    assert r_cc.get_json()["features_count"] == 40
    assert r_cc.get_json()["language"] == "ta"

    post_endpoints = [
        # Crop & Perimeter (10)
        ("/api/farming40/crop/wild-animal", {"count": 3}),
        ("/api/farming40/crop/stray-cattle", {"breach_count": 2}),
        ("/api/farming40/crop/theft-night", {"sacks_moved": 4}),
        ("/api/farming40/crop/fire-smoke", {"smoke_confidence": 0.9}),
        ("/api/farming40/crop/bird-flock", {"flock_size": 30}),
        ("/api/farming40/crop/greenhouse-tear", {"tear_detected": True}),
        ("/api/farming40/crop/nursery-shading", {"shade_net_deployed": False}),
        ("/api/farming40/crop/orchard-frost", {"ambient_temp_c": 2.5}),
        ("/api/farming40/crop/gate-tamper", {"tamper_detected": True}),
        ("/api/farming40/crop/solar-watch", {"night_motion": True}),
        # Livestock & Dairy (10)
        ("/api/farming40/livestock/cattle-headcount", {"expected": 40, "detected": 38}),
        ("/api/farming40/livestock/calving-distress", {"lying_minutes": 80}),
        ("/api/farming40/livestock/milking-hygiene", {"gloves_worn": False}),
        ("/api/farming40/livestock/poultry-huddle", {"cluster_density": 0.85}),
        ("/api/farming40/livestock/feed-trough", {"fill_pct": 10}),
        ("/api/farming40/livestock/predator-coop", {"night_detected": True}),
        ("/api/farming40/livestock/milk-can-tamper", {"lid_opened_unauthorized": True}),
        ("/api/farming40/livestock/barn-fan", {"fan_rpm_zero": True}),
        ("/api/farming40/livestock/immobility", {"immobile_minutes": 120}),
        ("/api/farming40/livestock/egg-count", {"counted_trays": 145, "expected_trays": 150}),
        # Storage & Irrigation (10)
        ("/api/farming40/storage/cold-door", {"open_minutes": 10}),
        ("/api/farming40/storage/silo-leak", {"wet_patch_detected": True}),
        ("/api/farming40/storage/borewell-pump", {"dry_run_detected": True}),
        ("/api/farming40/storage/canal-overflow", {"overflow_detected": True}),
        ("/api/farming40/storage/chemical-lock", {"unauthorized_entry": True}),
        ("/api/farming40/storage/rodent-godown", {"rodent_detections_night": 5}),
        ("/api/farming40/storage/packhouse-grading", {"labels_missing": 2}),
        ("/api/farming40/storage/weighbridge", {"visual_fill_pct": 60, "declared_tonnes": 9.0}),
        ("/api/farming40/storage/generator-fuel", {"night_siphoning": True}),
        ("/api/farming40/storage/mandi-seal", {"seal_verified": True}),
        # Machinery & Labor (6 POST + 4 GET = 10)
        ("/api/farming40/ops/tractor-checkout", {"returned_on_time": False}),
        ("/api/farming40/ops/sprayer-ppe", {"workers": 5, "ppe_compliant": 3}),
        ("/api/farming40/ops/harvester-downtime", {"idle_minutes": 60}),
        ("/api/farming40/ops/well-pit-guard", {"person_near_edge": True, "lone_worker": True}),
        ("/api/farming40/ops/labor-attendance", {"expected_workers": 20, "present_workers": 18}),
        ("/api/farming40/ops/tractor-fuel", {"off_hours_person_near_tank": True}),
    ]
    assert len(post_endpoints) == 36
    for url, payload in post_endpoints:
        res = client.post(url, json=payload, headers=headers)
        assert res.status_code == 200, f"Failed {url}: {res.data}"

    for get_url in [
        "/api/farming40/summary/morning-brief?lang=hi",
        "/api/farming40/summary/highlights",
        "/api/farming40/summary/protection-score",
        "/api/farming40/summary/plot-leaderboard",
    ]:
        res = client.get(get_url, headers=headers)
        assert res.status_code == 200, f"Failed {get_url}: {res.data}"
