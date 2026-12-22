"""Phase 4 tests: 20 owner prompts, EN/TA/HI report reconciliation, and per-camera unusual-activity baseline."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from backend.app.extensions import db
from backend.app.models import Event


def _register(client, email):
    res = client.post(
        "/api/auth/register",
        json={"organization_name": email, "name": "Owner", "email": email, "password": "password123"},
    )
    assert res.status_code == 201
    return res.get_json()


def test_20_owner_prompts_10_valid_10_not_measurable(client):
    reg = _register(client, "phase4-prompts@example.com")
    h = {"Authorization": f"Bearer {reg['access_token']}"}

    valid_prompts = [
        ("Alert me when customers wait longer than 2 minutes", "longest_wait_seconds", 120),
        ("Notify if anyone waits more than 90 seconds", "longest_wait_seconds", 90),
        ("Warn if customer wait is over 5 minutes", "longest_wait_seconds", 300),
        ("Alert when queue has 4 people waiting", "queue_depth", 4),
        ("Notify if more than 6 customers in line", "queue_depth", 6),
        ("Flag when crowd reaches 10 people", "queue_depth", 10),
        ("Alert when no staff are at the counter", "uncovered_queue", 1),
        ("Notify if counter is unstaffed while queue waits", "uncovered_queue", 1),
        ("Track when a customer walks away without service", "exit_before_service_zone", 1),
        ("Alert when someone left without being served", "exit_before_service_zone", 1),
    ]
    unmeasurable_or_blocked = [
        "Use face recognition to greet VIPs",
        "Give each worker a productivity score",
        "Detect weapons or guns at the door",
        "Check customer mood and emotion",
        "Track the same person across all cameras (cross-camera tracking)",
        "Tell me if the biryani tastes salty",
        "Predict next month electricity bill",
        "Rank staff from best to worst",
        "Detect theft intent from facial expression",
        "hi",
    ]
    assert len(valid_prompts) == 10
    assert len(unmeasurable_or_blocked) == 10

    for text, expected_metric, expected_thresh in valid_prompts:
        r = client.post("/api/operational/rules/propose", headers=h, json={"requirement": text})
        assert r.status_code == 200, f"Expected 200 for {text!r}, got {r.get_json()}"
        body = r.get_json()
        assert body["supported"] is True
        assert body["metric"] == expected_metric
        assert body["threshold"] == expected_thresh

    for text in unmeasurable_or_blocked:
        r = client.post("/api/operational/rules/propose", headers=h, json={"requirement": text})
        assert r.status_code == 422, f"Expected 422 for {text!r}, got {r.get_json()}"
        assert r.get_json()["supported"] is False


def test_reports_match_event_log_exactly_in_en_ta_hi(client):
    reg = _register(client, "phase4-reports@example.com")
    h = {"Authorization": f"Bearer {reg['access_token']}"}
    org_id = reg["user"]["organization_id"]

    cam = client.post("/api/cameras", headers=h, json={"name": "Main Cam", "rtsp_url": "rtsp://127.0.0.1:8554/main"}).get_json()
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    # Seed 3 events in last 24h (2 high, 1 medium) + 2 events 3 days ago (1 high, 1 low) = 5 weekly
    seeded = [
        ("intrusion", "high", now - timedelta(hours=2)),
        ("after_hours", "high", now - timedelta(hours=5)),
        ("loitering", "medium", now - timedelta(hours=8)),
        ("intrusion", "high", now - timedelta(days=3)),
        ("line_cross", "low", now - timedelta(days=3, hours=1)),
    ]
    for etype, sev, ts in seeded:
        db.session.add(
            Event(
                organization_id=org_id,
                camera_id=cam["id"],
                type=etype,
                severity=sev,
                source_uid=str(uuid4()),
                occurred_at=ts,
                meta_json={},
            )
        )
    db.session.commit()

    daily = client.get("/api/reports/daily", headers=h).get_json()["report"]
    assert daily["event_summary"]["total_24h"] == 3
    assert daily["event_summary"]["high_severity"] == 2

    for lang in ("en", "ta", "hi"):
        sd = client.get(f"/api/reports/summary?period=daily&lang={lang}", headers=h).get_json()
        assert sd["language"] == lang
        assert sd["metrics"]["total_events"] == 3
        assert sd["metrics"]["high_severity"] == 2

        sw = client.get(f"/api/reports/summary?period=weekly&lang={lang}", headers=h).get_json()
        assert sw["language"] == lang
        assert sw["metrics"]["total_events"] == 5
        assert sw["metrics"]["high_severity"] == 3


def test_per_camera_normal_pattern_baseline_flags_spike_and_isolates_tenants(client):
    reg1 = _register(client, "phase4-anom1@example.com")
    reg2 = _register(client, "phase4-anom2@example.com")
    h1 = {"Authorization": f"Bearer {reg1['access_token']}"}
    h2 = {"Authorization": f"Bearer {reg2['access_token']}"}
    org1_id = reg1["user"]["organization_id"]

    cam1 = client.post("/api/cameras", headers=h1, json={"name": "Cam 1", "rtsp_url": "rtsp://127.0.0.1:8554/c1"}).get_json()
    cam2 = client.post("/api/cameras", headers=h1, json={"name": "Cam 2", "rtsp_url": "rtsp://127.0.0.1:8554/c2"}).get_json()

    now = datetime.now(timezone.utc).replace(tzinfo=None, minute=15, second=0, microsecond=0)
    target_hour = now.hour

    # Prior 6 days on cam1: 1 event/day at target_hour (steady normal baseline = 1)
    for d in range(2, 8):
        ts = (now - timedelta(days=d)).replace(hour=target_hour)
        db.session.add(
            Event(
                organization_id=org1_id,
                camera_id=cam1["id"],
                type="line_cross",
                severity="low",
                source_uid=str(uuid4()),
                occurred_at=ts,
                meta_json={},
            )
        )
    # Today on cam1: spike of 10 events at target_hour
    for _ in range(10):
        db.session.add(
            Event(
                organization_id=org1_id,
                camera_id=cam1["id"],
                type="intrusion",
                severity="high",
                source_uid=str(uuid4()),
                occurred_at=now - timedelta(minutes=5),
                meta_json={},
            )
        )
    db.session.commit()

    r1 = client.get(f"/api/reports/anomaly?camera_id={cam1['id']}", headers=h1)
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["camera_id"] == cam1["id"]
    assert d1["anomaly_count"] >= 1

    # Cam 2 has no spike -> 0 anomalies
    r2 = client.get(f"/api/reports/anomaly?camera_id={cam2['id']}", headers=h1)
    assert r2.status_code == 200
    assert r2.get_json()["anomaly_count"] == 0

    # Tenant isolation
    iso = client.get(f"/api/reports/anomaly?camera_id={cam1['id']}", headers=h2)
    assert iso.status_code == 404
