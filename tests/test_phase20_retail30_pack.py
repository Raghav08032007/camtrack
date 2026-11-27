"""Phase 20 tests: All 30 Major Retail Pain-Point Features tested end-to-end."""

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
        "organization_name": "MegaMart Retail",
        "name": "Owner",
        "email": "mega30@test.com",
        "password": "password123",
        "business_type": "retail",
    })
    r = client.post("/api/auth/login", json={"email": "mega30@test.com", "password": "password123"})
    return {"Authorization": f"Bearer {json.loads(r.data)['access_token']}"}


def test_all_30_retail_features_end_to_end(client):
    h = _auth(client)

    # 1-8 Loss Prevention & Cash
    assert json.loads(client.post("/api/retail30/pos/sweethearting", headers=h, json={"items_passed_scanner": 6, "items_billed_pos": 4}).data)["unscanned_items"] == 2
    assert json.loads(client.post("/api/retail30/lp/eas-bypass", headers=h, json={"exit_crossed": True, "tag_alarm_triggered": True, "receipt_verified": False}).data)["alert_triggered"] is True
    assert json.loads(client.post("/api/retail30/pos/refund-verify", headers=h, json={"refund_issued": True, "customer_at_counter": False}).data)["refund_fraud_risk"] is True
    assert json.loads(client.post("/api/retail30/lp/staff-exit-audit", headers=h, json={"exiting_staff_with_bag": 3, "bag_checks_completed": 3}).data)["compliant"] is True
    assert json.loads(client.post("/api/retail30/lp/bob-check", headers=h, json={"lower_rack_items": 2, "scanned_heavy_items": 1}).data)["bob_missed_items"] == 1
    assert json.loads(client.post("/api/retail30/lp/tag-swap", headers=h, json={"dwell_seconds": 50, "hand_manipulations": 4}).data)["suspect_tag_swap"] is True
    assert json.loads(client.post("/api/retail30/pos/safe-drop", headers=h, json={"till_cash_rupees": 15000, "safe_drop_completed": False}).data)["safe_drop_overdue"] is True
    assert json.loads(client.post("/api/retail30/lp/trash-out", headers=h, json={"outside_schedule": True, "heavy_opaque_bags": 2}).data)["pilferage_alert"] is True

    # 9-15 Inventory & Merchandising
    assert json.loads(client.post("/api/retail30/inv/produce-rotation", headers=h, json={"hours_since_rotation": 5}).data)["rotation_due"] is True
    assert json.loads(client.post("/api/retail30/inv/promo-display", headers=h, json={"display_occupied_pct": 85, "lighting_ok": True}).data)["promo_compliant"] is True
    assert json.loads(client.post("/api/retail30/inv/chiller-door", headers=h, json={"open_seconds": 120}).data)["door_ajar_alert"] is True
    assert json.loads(client.post("/api/retail30/inv/aisle-blockage", headers=h, json={"blocked_area_pct": 35}).data)["aisle_blocked"] is True
    assert json.loads(client.post("/api/retail30/inv/return-crate", headers=h, json={"crates_returned": 4, "unit_rupees": 300}).data)["credit_note_value_rupees"] == 1200.0
    assert client.get("/api/retail30/inv/shrink-hotspot", headers=h).status_code == 200
    assert json.loads(client.post("/api/retail30/inv/auto-reorder", headers=h, json={"consecutive_empty_checks": 3}).data)["reorder_triggered"] is True

    # 16-21 CX & Conversion
    assert json.loads(client.post("/api/retail30/cx/trial-room", headers=h, json={"items_in": 4, "items_out": 3}).data)["missing_items"] == 1
    assert json.loads(client.post("/api/retail30/cx/priority-queue", headers=h, json={"wait_seconds": 110, "priority_guest_detected": True}).data)["assist_needed"] is True
    assert json.loads(client.post("/api/retail30/cx/conversion-funnel", headers=h, json={"entrances": 100, "aisle_dwellers": 60, "billed_customers": 40}).data)["conversion_pct"] == 40.0
    assert json.loads(client.post("/api/retail30/cx/parking-turnover", headers=h, json={"occupied_bays": 8, "total_bays": 10, "overstay_vehicles": 1}).data)["overstay_alert"] is True
    assert json.loads(client.post("/api/retail30/cx/abandoned-cart", headers=h, json={"stationary_minutes": [4, 20]}).data)["abandoned_count"] == 1
    assert json.loads(client.post("/api/retail30/cx/surge-predictor", headers=h, json={"expected_footfall_per_hr": 80}).data)["recommended_open_counters"] == 4

    # 22-30 Summaries, Highlights & Ops
    assert client.get("/api/retail30/summary/manager-scorecard", headers=h).status_code == 200
    assert client.get("/api/retail30/summary/highlights", headers=h).status_code == 200
    assert client.get("/api/retail30/summary/loss-breakdown", headers=h).status_code == 200
    assert client.get("/api/retail30/summary/store-leaderboard", headers=h).status_code == 200
    assert json.loads(client.post("/api/retail30/ops/greet-compliance", headers=h, json={"customer_entries": 50, "greeted_within_30s": 45}).data)["needs_coaching"] is False
    assert json.loads(client.post("/api/retail30/ops/uniform-check", headers=h, json={"staff_total": 10, "staff_in_uniform": 9}).data)["compliant"] is True
    assert json.loads(client.post("/api/retail30/ops/evening-lock", headers=h, json={"shutter_locked": True, "safe_locked": True, "store_empty": True}).data)["evening_lock_verified"] is True
    assert json.loads(client.get("/api/retail30/summary/monthly-loss-report", headers=h).data)["audit_ready"] is True
    for lang in ("en", "ta", "hi"):
        assert json.loads(client.get(f"/api/retail30/summary/morning-brief?lang={lang}", headers=h).data)["language"] == lang
