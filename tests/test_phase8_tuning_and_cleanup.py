"""Phase 8 tests: Alert feedback threshold tuning suggestions & tenant isolation."""
from datetime import datetime, timezone
from uuid import uuid4


def _register(client, email):
    res = client.post(
        "/api/auth/register",
        json={"organization_name": email, "name": "Owner", "email": email, "password": "password123"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def test_rule_tuning_suggests_relax_when_false_alarms_dominate(client):
    h1 = _register(client, "tune-owner1@example.com")
    h2 = _register(client, "tune-owner2@example.com")

    cam = client.post(
        "/api/cameras",
        headers=h1,
        json={"name": "Front Queue", "rtsp_url": "rtsp://127.0.0.1:8554/front"},
    ).get_json()
    cam_id = cam["id"]

    # Create required queue/service/exit zones so rule activation succeeds
    for kind, a, b in [("queue", 0.0, 0.3), ("service", 0.3, 0.6), ("exit", 0.6, 0.9)]:
        r = client.post(
            f"/api/cameras/{cam_id}/zones",
            headers=h1,
            json={
                "type": kind,
                "name": kind,
                "polygon_json": [{"x": a, "y": 0}, {"x": b, "y": 0}, {"x": b, "y": 1}, {"x": a, "y": 1}],
            },
        )
        assert r.status_code == 201, r.get_json()

    rule_res = client.post(
        "/api/operational/rules",
        headers=h1,
        json={
            "camera_id": cam_id,
            "requirement": "Alert on wait >= 60s",
            "metric": "longest_wait_seconds",
            "threshold": 60,
            "cooldown_seconds": 120,
        },
    )
    assert rule_res.status_code == 201, rule_res.get_json()
    rule_id = rule_res.get_json()["id"]

    # Create 2 ops_watch_alert events via edge API (rule cooldown=120s -> space them by DB directly)
    from backend.app.extensions import db
    from backend.app.models import Event

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for fb in ("false_alarm", "false_alarm"):
        db.session.add(
            Event(
                organization_id=cam["organization_id"],
                camera_id=cam_id,
                type="ops_watch_alert",
                severity="medium",
                source_uid=str(uuid4()),
                occurred_at=now,
                feedback=fb,
                meta_json={"rule_id": rule_id, "metric": "longest_wait_seconds", "observed_value": 65, "threshold": 60},
            )
        )
    db.session.commit()

    # Check tuning suggestion recommends relaxing threshold (+25%) and doubling cooldown
    tune_res = client.get(f"/api/operational/rules/tuning?camera_id={cam_id}", headers=h1)
    assert tune_res.status_code == 200
    sugs = tune_res.get_json()["suggestions"]
    assert len(sugs) == 1
    s = sugs[0]
    assert s["action"] == "relax"
    assert s["feedback"]["false_alarm"] == 2
    assert s["feedback"]["false_alarm_pct"] == 100.0
    assert s["suggested_threshold"] == 75
    assert s["suggested_cooldown_seconds"] == 240

    # Tenant isolation: org 2 cannot query org 1's camera tuning
    iso_res = client.get(f"/api/operational/rules/tuning?camera_id={cam_id}", headers=h2)
    assert iso_res.status_code == 404
