"""Phase 3 tests: DB-persisted retention & floorplan, disk-full eviction, clips & 20-question search."""
import os
import time
from datetime import datetime, timezone
from uuid import uuid4

from backend.app.extensions import db
from backend.app.models import Event, Organization


def _register(client, email):
    res = client.post(
        "/api/auth/register",
        json={"organization_name": email, "name": "Owner", "email": email, "password": "password123"},
    )
    assert res.status_code == 201
    return res.get_json()


def test_clearcam_retention_and_floorplan_persist_in_db(client):
    reg = _register(client, "phase3-db@example.com")
    h = {"Authorization": f"Bearer {reg['access_token']}"}
    org_id = reg["user"]["organization_id"]

    r1 = client.post("/api/clearcam/retention-policy", headers=h, json={"retention_days": 14, "max_storage_gb": 12.5})
    assert r1.status_code == 200
    assert r1.get_json()["retention_days"] == 14

    r2 = client.post(
        "/api/clearcam/floorplan",
        headers=h,
        json={"name": "Shop Ground Floor", "pins": [{"camera_id": 1, "x": 0.4, "y": 0.6}]},
    )
    assert r2.status_code == 200

    # Verify persisted directly in SQLAlchemy Organization row
    org = db.session.get(Organization, org_id)
    assert org.retention_days == 14
    assert org.max_storage_gb == 12.5
    assert org.floorplan_json["name"] == "Shop Ground Floor"
    assert len(org.floorplan_json["pins"]) == 1

    assert client.get("/api/clearcam/retention-policy", headers=h).get_json()["retention_days"] == 14
    assert client.get("/api/clearcam/floorplan", headers=h).get_json()["name"] == "Shop Ground Floor"


def test_storage_retention_and_disk_full_eviction_with_tenant_isolation(client, app):
    reg1 = _register(client, "phase3-evict1@example.com")
    reg2 = _register(client, "phase3-evict2@example.com")
    h1 = {"Authorization": f"Bearer {reg1['access_token']}"}
    org1_id = reg1["user"]["organization_id"]
    org2_id = reg2["user"]["organization_id"]

    storage = app.config["STORAGE"]
    # Write 3 clips for org1 (1 expired > 7 days old, 1 older, 1 newest) and 1 clip for org2
    old_k = f"org_{org1_id}/clips/old_expired.mp4"
    mid_k = f"org_{org1_id}/clips/mid.mp4"
    new_k = f"org_{org1_id}/clips/newest.mp4"
    other_k = f"org_{org2_id}/clips/other.mp4"

    storage.save_bytes(old_k, b"A" * 100)
    storage.save_bytes(mid_k, b"B" * 100)
    storage.save_bytes(new_k, b"C" * 100)
    storage.save_bytes(other_k, b"D" * 100)

    now = time.time()
    os.utime(storage.get_path(old_k), (now - 10 * 86400, now - 10 * 86400))
    os.utime(storage.get_path(mid_k), (now - 2 * 3600, now - 2 * 3600))
    os.utime(storage.get_path(new_k), (now - 60, now - 60))

    client.post("/api/clearcam/retention-policy", headers=h1, json={"retention_days": 7, "max_storage_gb": 1.0})
    # The endpoint uses only the saved policy (a caller cannot pass a smaller size): the expired clip goes.
    res = client.post("/api/clearcam/enforce-retention", headers=h1, json={"max_bytes_override": 120})
    assert res.status_code == 200
    body = res.get_json()
    assert body["deleted_files"] == 1 and body["freed_bytes"] == 100
    assert not storage.exists(old_k) and storage.exists(mid_k)
    # Over the size cap, the oldest remaining footage goes first (120-byte cap, two 100-byte clips left).
    res2 = storage.enforce_retention(f"org_{org1_id}", max_bytes=120, retention_days=7)
    assert res2["deleted_files"] == 1 and res2["freed_bytes"] == 100 and res2["remaining_bytes"] == 100
    assert not storage.exists(mid_k)
    assert storage.exists(new_k)
    assert storage.exists(other_k)  # Org 2 untouched


def test_20_plain_language_search_questions_against_ground_truth(client):
    reg = _register(client, "phase3-search@example.com")
    h = {"Authorization": f"Bearer {reg['access_token']}"}
    org_id = reg["user"]["organization_id"]

    cam_door = client.post("/api/cameras", headers=h, json={"name": "Front Door", "rtsp_url": "rtsp://127.0.0.1:8554/door"}).get_json()
    cam_gate = client.post("/api/cameras", headers=h, json={"name": "Loading Gate", "rtsp_url": "rtsp://127.0.0.1:8554/gate"}).get_json()
    cam_cash = client.post("/api/cameras", headers=h, json={"name": "Cashier Counter", "rtsp_url": "rtsp://127.0.0.1:8554/cash"}).get_json()

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    seeded = [
        (cam_door["id"], "intrusion", "high", {"zone_name": "Vault", "note": "person entered vault"}),
        (cam_door["id"], "after_hours", "high", {"zone_name": "Lobby", "note": "night entry"}),
        (cam_gate["id"], "vehicle_gate_entry", "low", {"plate": "TN45AB1234", "label": "truck"}),
        (cam_cash["id"], "queue_surge", "medium", {"queue_length": 6}),
        (cam_cash["id"], "counter_unstaffed", "medium", {"unstaffed_seconds": 120}),
        (cam_door["id"], "loitering", "medium", {"dwell_seconds": 140}),
        (cam_door["id"], "line_cross", "low", {"direction": "in"}),
        (cam_gate["id"], "camera_dark_blocked", "high", {"mean_luma": 5.2}),
        (cam_cash["id"], "camera_blurred", "medium", {"lap_var": 12.1}),
    ]
    for cid, etype, sev, meta in seeded:
        db.session.add(
            Event(
                organization_id=org_id,
                camera_id=cid,
                type=etype,
                severity=sev,
                source_uid=str(uuid4()),
                occurred_at=now,
                meta_json=meta,
            )
        )
    db.session.commit()

    # 20 plain-language owner questions -> expected ground-truth event type
    questions = [
        ("Were there any intrusion alerts?", "intrusion"),
        ("Show night entry events", "after_hours"),
        ("Did any vehicle arrive at the loading gate?", "vehicle_gate_entry"),
        ("Find car plate TN45AB1234", "vehicle_gate_entry"),
        ("Was there a long queue at the cashier?", "queue_surge"),
        ("When was the counter unstaffed?", "counter_unstaffed"),
        ("Any loitering near the front door?", "loitering"),
        ("Show dwell events", "loitering"),
        ("What happened at the Vault?", "intrusion"),
        ("Show high severity alerts", "intrusion"),
        ("Were there any critical alerts?", "intrusion"),
        ("Did anyone cross the line at the door?", "line_cross"),
        ("Is any camera dark or blocked?", "camera_dark_blocked"),
        ("Which camera is blurred?", "camera_blurred"),
        ("Show events on Loading Gate", "vehicle_gate_entry"),
        ("What happened at Cashier Counter?", "queue_surge"),
        ("Find trespass near Lobby", "after_hours"),
        ("Did any truck stop at the gate?", "vehicle_gate_entry"),
        ("Was the counter empty?", "counter_unstaffed"),
        ("Show urgent alerts at Front Door", "intrusion"),
    ]
    assert len(questions) == 20
    for q, expected_type in questions:
        res = client.get(f"/api/events/search?q={q}", headers=h)
        assert res.status_code == 200
        returned_types = [e["type"] for e in res.get_json()["events"]]
        assert expected_type in returned_types, f"Query {q!r} missed {expected_type}, got {returned_types}"


def test_only_owners_and_managers_can_change_or_enforce_retention(client):
    from backend.app.models import AuditLog

    reg = _register(client, "phase3-ret-rbac@example.com")
    h = {"Authorization": f"Bearer {reg['access_token']}"}
    assert client.post("/api/users/invite", headers=h, json={
        "name": "Inst", "email": "view-ret@example.com", "password": "password123", "role": "installer"}).status_code == 201
    tok = client.post("/api/auth/login", json={"email": "view-ret@example.com", "password": "password123"}).get_json()["access_token"]
    hv = {"Authorization": f"Bearer {tok}"}
    assert client.post("/api/clearcam/retention-policy", headers=hv, json={"retention_days": 1}).status_code == 403
    assert client.post("/api/clearcam/enforce-retention", headers=hv, json={}).status_code == 403
    assert client.get("/api/clearcam/retention-policy", headers=hv).status_code == 200  # anyone may read it
    for bad in ({"retention_days": 0}, {"retention_days": 400}, {"retention_days": "a week"},
                {"max_storage_gb": 0}, {"max_storage_gb": "nan"}, {"max_storage_gb": 1e9}):
        assert client.post("/api/clearcam/retention-policy", headers=h, json=bad).status_code == 400, bad
    assert client.post("/api/clearcam/retention-policy", headers=h, json={"retention_days": 10, "max_storage_gb": 2}).status_code == 200
    assert AuditLog.query.filter_by(action="SET_RETENTION").count() == 1
