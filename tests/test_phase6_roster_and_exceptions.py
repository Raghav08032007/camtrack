"""Phase 6 tests: opt-in staff roster, badge/QR shift presence summary (no efficiency score) & POS exception review."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from backend.app.extensions import db
from backend.app.models import Event, ShiftCheckIn


def _register(client, email):
    res = client.post(
        "/api/auth/register",
        json={"organization_name": email, "name": "Owner", "email": email, "password": "password123"},
    )
    assert res.status_code == 201
    return res.get_json()


def test_consent_gated_staff_roster_and_shift_presence_summary_no_efficiency_score(client):
    reg1 = _register(client, "phase6-staff1@example.com")
    reg2 = _register(client, "phase6-staff2@example.com")
    h1 = {"Authorization": f"Bearer {reg1['access_token']}"}
    h2 = {"Authorization": f"Bearer {reg2['access_token']}"}
    org1_id = reg1["user"]["organization_id"]

    cam = client.post("/api/cameras", headers=h1, json={"name": "Counter Cam", "rtsp_url": "rtsp://127.0.0.1:8554/c"}).get_json()

    # 1. Staff member without consent cannot check in -> 403
    m_no = client.post(
        "/api/staff/roster",
        headers=h1,
        json={"name": "Arun", "badge_code": "BADGE-01", "consent_granted": False},
    )
    assert m_no.status_code == 201
    ci_blocked = client.post("/api/staff/checkin", headers=h1, json={"staff_id": m_no.get_json()["id"]})
    assert ci_blocked.status_code == 403

    # 2. Staff member with opt-in consent checks in by badge
    m_yes = client.post(
        "/api/staff/roster",
        headers=h1,
        json={"name": "Priya", "badge_code": "BADGE-02", "consent_granted": True, "consent_method": "signed_form"},
    )
    assert m_yes.status_code == 201
    assert m_yes.get_json()["consent_recorded_at"] is not None

    ci = client.post(
        "/api/staff/checkin",
        headers=h1,
        json={"badge_code": "BADGE-02", "camera_id": cam["id"], "method": "qr"},
    )
    assert ci.status_code == 201
    ci_id = ci.get_json()["id"]

    # Backdate check-in by 60 minutes and seed 3 present + 1 away counter observations
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    row = db.session.get(ShiftCheckIn, ci_id)
    row.checked_in_at = now - timedelta(minutes=60)
    row.checked_out_at = now
    for mins_ago, counter_people in [(45, 1), (30, 1), (15, 1), (5, 0)]:
        db.session.add(
            Event(
                organization_id=org1_id,
                camera_id=cam["id"],
                type="service_observation",
                severity="info",
                source_uid=str(uuid4()),
                occurred_at=now - timedelta(minutes=mins_ago),
                meta_json={"counter_zone_people": counter_people, "queue_depth": 0, "longest_wait_seconds": 0},
            )
        )
    db.session.commit()

    sum_res = client.get("/api/staff/shift-summary", headers=h1)
    assert sum_res.status_code == 200
    sd = sum_res.get_json()
    assert "No face recognition or per-employee efficiency score" in sd["policy_note"]
    assert len(sd["summaries"]) == 1
    s0 = sd["summaries"][0]
    assert s0["shift_minutes"] == 60.0
    assert s0["time_at_post_minutes"] == 45.0
    assert s0["away_from_post_minutes"] == 15.0
    assert "efficiency_score" not in s0
    assert "productivity_score" not in s0

    # Tenant isolation
    assert client.get("/api/staff/shift-summary", headers=h2).get_json()["summaries"] == []


def test_pos_exception_human_review_and_false_flag_rate(client):
    reg1 = _register(client, "phase6-pos1@example.com")
    reg2 = _register(client, "phase6-pos2@example.com")
    h1 = {"Authorization": f"Bearer {reg1['access_token']}"}
    h2 = {"Authorization": f"Bearer {reg2['access_token']}"}

    imp = client.post(
        "/api/pos/import",
        headers=h1,
        json={
            "csv_text": "receipt_id,occurred_at,exception_type,amount_rupees\n"
                        "B1,2026-12-20 10:00,void,300\nB2,2026-12-20 10:05,no_sale_drawer,500\n"
        },
    )
    assert imp.status_code == 201
    excs = imp.get_json()["exceptions"]
    assert len(excs) == 2

    # Confirm 1, Dismiss 1 -> 50.0% false-flag rate
    r1 = client.patch(f"/api/pos/exceptions/{excs[0]['id']}/review", headers=h1, json={"review_status": "confirmed", "review_notes": "Valid void"})
    assert r1.status_code == 200
    assert r1.get_json()["review_status"] == "confirmed"

    r2 = client.patch(f"/api/pos/exceptions/{excs[1]['id']}/review", headers=h1, json={"review_status": "dismissed", "review_notes": "Change drawer check"})
    assert r2.status_code == 200
    assert r2.get_json()["review_status"] == "dismissed"

    lst = client.get("/api/pos/exceptions", headers=h1).get_json()
    assert lst["confirmed_count"] == 1
    assert lst["dismissed_count"] == 1
    assert lst["pending_count"] == 0
    assert lst["false_flag_rate_pct"] == 50.0

    # Tenant isolation
    iso = client.patch(f"/api/pos/exceptions/{excs[0]['id']}/review", headers=h2, json={"review_status": "confirmed"})
    assert iso.status_code == 404
