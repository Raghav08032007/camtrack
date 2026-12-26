"""Phase 12 privacy: automatic retention, deleting footage on request, data export, closing an account, blurred
exported footage, honest signage and limited emergency links."""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from backend.app import privacy
from backend.app.extensions import db
from backend.app.models import AuditLog, Event, Organization, User

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "edge-agent"))


def _shop(client, email, name="Privacy Shop"):
    r = client.post("/api/auth/register", json={"organization_name": name, "name": "O", "email": email,
                                                 "password": "password123"}).get_json()
    h = {"Authorization": f"Bearer {r['access_token']}"}
    site = client.post("/api/sites", headers=h, json={"name": "Main"}).get_json()
    cam = client.post("/api/cameras", headers=h, json={"site_id": site["id"], "name": "Door",
                                                       "rtsp_url": "rtsp://user:pw@192.168.1.30/s"}).get_json()
    return r, h, cam


def _event_with_files(app, org_id, cam_id, when, name):
    storage = app.config["STORAGE"]
    snap = storage.save_bytes(f"org_{org_id}/snapshots/{name}.jpg", b"jpg-" + name.encode())
    clip = storage.save_bytes(f"org_{org_id}/clips/{name}.webm", b"webm-" + name.encode())
    e = Event(organization_id=org_id, camera_id=cam_id, type="intrusion", severity="high", occurred_at=when,
              snapshot_path=snap, clip_path=clip)
    db.session.add(e)
    db.session.commit()
    return e, storage.get_path(snap), storage.get_path(clip)


def test_retention_deletes_old_files_clears_their_events_and_is_scheduled(app, client):
    reg, h, cam = _shop(client, "ret@example.com")
    org = db.session.get(Organization, reg["user"]["organization_id"])
    org.retention_days = 7
    old, old_snap, old_clip = _event_with_files(app, org.id, cam["id"], datetime.utcnow() - timedelta(days=9), "old")
    new, new_snap, _ = _event_with_files(app, org.id, cam["id"], datetime.utcnow(), "new")
    past = time.time() - 9 * 86400
    for p in (old_snap, old_clip):
        os.utime(p, (past, past))
    deleted = privacy.run_retention_all(app)
    assert deleted == 2 and not old_snap.exists() and new_snap.exists()
    db.session.expire_all()
    assert db.session.get(Event, old.id).snapshot_path is None and db.session.get(Event, new.id).snapshot_path
    assert AuditLog.query.filter_by(action="RETENTION_SWEEP", organization_id=org.id).count() == 1

    org.max_storage_gb = 1e-9  # the size cap removes oldest first
    db.session.commit()
    assert privacy.run_retention_all(app) >= 1

    class FakeScheduler:
        jobs = {}

        def add_job(self, **kw):
            self.jobs[kw["id"]] = kw

    s = FakeScheduler()
    privacy.schedule(s, app)
    assert s.jobs["retention_sweep"]["minutes"] == 60 and s.jobs["retention_sweep"]["func"] is privacy.run_retention_all


def test_footage_is_deleted_for_a_window_and_camera_only(app, client):
    reg, h, cam = _shop(client, "del@example.com")
    org_id = reg["user"]["organization_id"]
    cam2 = client.post("/api/cameras", headers=h, json={"site_id": cam["site_id"], "name": "Till",
                                                        "rtsp_url": "rtsp://192.168.1.31/s"}).get_json()
    t = datetime(2026, 12, 20, 10, 0)  # UTC; the shop is in Asia/Kolkata (+05:30)
    inside, in_snap, in_clip = _event_with_files(app, org_id, cam["id"], t, "inside")
    other_cam, oc_snap, _ = _event_with_files(app, org_id, cam2["id"], t, "othercam")
    later, late_snap, _ = _event_with_files(app, org_id, cam["id"], t + timedelta(hours=3), "later")
    other_reg, other_h, other_cam_b = _shop(client, "del-b@example.com", "B")
    b_evt, b_snap, _ = _event_with_files(app, other_reg["user"]["organization_id"], other_cam_b["id"], t, "b")

    r = client.post("/api/privacy/delete-footage", headers=h, json={
        "start": "2026-12-20T15:00", "end": "2026-12-20T16:00", "camera_id": cam["id"]})  # 09:30-10:30 UTC
    assert r.status_code == 200 and r.get_json() == {"deleted_files": 2, "events_updated": 1}
    assert not in_snap.exists() and not in_clip.exists()
    assert oc_snap.exists() and late_snap.exists() and b_snap.exists()
    assert Event.query.count() == 4  # alerts stay, so counts stay right
    log = AuditLog.query.filter_by(action="FOOTAGE_DELETED").one()
    assert f"camera #{cam['id']}" in log.detail

    assert client.post("/api/privacy/delete-footage", headers=h, json={"start": "x", "end": "y"}).status_code == 400
    assert client.post("/api/privacy/delete-footage", headers=h, json={"start": "2026-12-20T16:00",
                                                                       "end": "2026-12-20T15:00"}).status_code == 400
    assert client.post("/api/privacy/delete-footage", headers=h, json={  # another shop's camera
        "start": "2026-12-20T00:00", "end": "2026-12-21T00:00", "camera_id": other_cam_b["id"]}).status_code == 404
    assert b_snap.exists()


def test_export_has_every_row_and_no_secrets(app, client):
    reg, h, cam = _shop(client, "exp@example.com")
    org_id = reg["user"]["organization_id"]
    _event_with_files(app, org_id, cam["id"], datetime.utcnow(), "e1")
    client.post("/api/integrations/keys", headers=h, json={"name": "k", "scopes": ["events:read"]})
    _shop(client, "exp-other@example.com", "Other Shop")
    r = client.get("/api/privacy/export", headers=h)
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    text = r.get_data(as_text=True)
    data = json.loads(text)
    assert data["tables"]["cameras"][0]["name"] == "Door" and len(data["tables"]["events"]) == 1
    assert data["tables"]["organizations"][0]["name"] == "Privacy Shop"
    assert "Other Shop" not in text and "exp-other@" not in text
    for secret_word in ("password_hash", "rtsp_url_encrypted", "mfa_secret", "key_hash", "api_key_hash", "pbkdf2:",
                        "scrypt:", "user:pw@", "gAAAA"):
        assert secret_word not in text, secret_word
    assert sorted(data["stored_files"]) == [f"org_{org_id}/clips/e1.webm", f"org_{org_id}/snapshots/e1.jpg"]
    assert AuditLog.query.filter_by(action="DATA_EXPORTED", organization_id=org_id).count() == 1


def test_closing_the_account_deletes_everything_and_nothing_else(app, client):
    reg, h, cam = _shop(client, "close@example.com", "Close Me")
    org_id = reg["user"]["organization_id"]
    _, snap, _ = _event_with_files(app, org_id, cam["id"], datetime.utcnow(), "c1")
    client.post("/api/integrations/keys", headers=h, json={"name": "k", "scopes": ["events:read"]})
    other, other_h, other_cam = _shop(client, "keep@example.com", "Keep Me")
    _, keep_snap, _ = _event_with_files(app, other["user"]["organization_id"], other_cam["id"], datetime.utcnow(), "k1")

    assert client.post("/api/privacy/close-account", headers=h, json={"password": "wrong", "confirm_name": "Close Me"}).status_code == 401
    assert client.post("/api/privacy/close-account", headers=h, json={"password": "password123", "confirm_name": "close me"}).status_code == 400
    r = client.post("/api/privacy/close-account", headers=h, json={"password": "password123", "confirm_name": "Close Me"})
    assert r.status_code == 200 and r.get_json()["deleted"]["files"] == 2

    for table in db.metadata.sorted_tables:
        col = table.c.id if table.name == "organizations" else table.c.get("organization_id")
        if col is not None:
            assert db.session.execute(db.select(db.func.count()).select_from(table).where(col == org_id)).scalar() == 0, table.name
    assert not snap.exists() and keep_snap.exists()
    assert db.session.get(Organization, other["user"]["organization_id"]).name == "Keep Me"
    assert client.get("/api/cameras", headers=other_h).get_json()["cameras"][0]["name"] == "Door"
    r = client.get("/api/cameras", headers=h)
    assert r.status_code == 401 and r.get_json()["reason_code"] == "NO_ACCOUNT"
    assert client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {reg['refresh_token']}"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "close@example.com", "password": "password123"}).status_code == 401


def test_only_the_owner_exports_deletes_or_closes(app, client):
    from werkzeug.security import generate_password_hash

    reg, h, cam = _shop(client, "own@example.com")
    db.session.add(User(organization_id=reg["user"]["organization_id"], email="m@example.com", name="M", role="manager",
                        password_hash=generate_password_hash("password123")))
    db.session.commit()
    mh = {"Authorization": "Bearer " + client.post("/api/auth/login", json={"email": "m@example.com",
                                                                            "password": "password123"}).get_json()["access_token"]}
    assert client.get("/api/privacy/summary", headers=mh).status_code == 200
    assert client.get("/api/audit-logs", headers=mh).status_code == 200
    for method, url in (("GET", "/api/privacy/export"), ("POST", "/api/privacy/delete-footage"),
                        ("POST", "/api/privacy/close-account")):
        assert client.open(url, method=method, headers=mh, json={}).status_code == 403, url


def test_the_audit_log_pages_and_filters(app, client):
    reg, h, cam = _shop(client, "audit@example.com")
    org_id = reg["user"]["organization_id"]
    for i in range(7):
        db.session.add(AuditLog(organization_id=org_id, user_id=reg["user"]["id"], action="TEST_A" if i % 2 else "TEST_B",
                                detail=f"row {i}"))
    db.session.commit()
    first = client.get("/api/audit-logs?limit=3", headers=h).get_json()
    assert len(first["audit_logs"]) == 3 and first["next_before_id"] and first["audit_logs"][0]["who"] == "O"
    seen = [r["id"] for r in first["audit_logs"]]
    nxt = client.get(f"/api/audit-logs?limit=3&before_id={first['next_before_id']}", headers=h).get_json()
    assert all(r["id"] < min(seen) for r in nxt["audit_logs"])
    only = client.get("/api/audit-logs?action=test_a", headers=h).get_json()
    assert {r["action"] for r in only["audit_logs"]} == {"TEST_A"} and len(only["audit_logs"]) == 3
    assert {"TEST_A", "TEST_B"} <= set(only["actions"])
    assert client.get("/api/audit-logs?before_id=abc", headers=h).status_code == 400


def test_exported_recordings_are_blurred_and_never_sent_unblurred(monkeypatch, tmp_path):
    import agent as agent_mod
    import buffer as buffer_mod
    from buffer import encode_clip
    from recorder import RecordingStore

    calls = []
    monkeypatch.setattr(buffer_mod, "blur_frame", lambda f: calls.append(1) or np.zeros_like(f))
    store = RecordingStore(tmp_path, disk_usage=lambda p: __import__("collections").namedtuple("U", "total used free")(
        100 * 2**30, 0, 100 * 2**30))
    t = datetime(2026, 12, 24, 6, 0)
    part = store.part_path(1, t)
    frames = [np.full((120, 160, 3), 200, np.uint8) for _ in range(5)]
    part.write_bytes(encode_clip(frames, fps=5.0)[0])
    store.finalize(part, t, t + timedelta(seconds=60))
    sent = []

    class R:
        status_code = 201

    def post(url, headers, timeout, data, files):
        sent.append(files["segment"][1])
        return R()

    payload = {"camera_id": 1, "start": "2026-12-24T06:00:10Z", "end": "2026-12-24T06:00:50Z", "blur": True}
    res = agent_mod.export_recording(store, payload, 1, "http://srv", {}, post=post)
    assert res["ok"] and res["faces_blurred"] is True and len(calls) == 5  # every frame went through the blur
    import cv2

    out = tmp_path / "out.webm"
    out.write_bytes(sent[0])
    cap = cv2.VideoCapture(str(out))
    ok, frame = cap.read()
    cap.release()
    assert ok and frame.max() < 20  # what was sent is the blurred picture

    monkeypatch.setattr(agent_mod, "blur_video", lambda data: b"")  # blurring fails
    sent.clear()
    res = agent_mod.export_recording(store, payload, 2, "http://srv", {}, post=post)
    assert res["ok"] is False and res["reason_code"] == "BLUR_FAILED" and sent == []
    res = agent_mod.export_recording(store, {**payload, "blur": False}, 3, "http://srv", {}, post=post)
    assert res["ok"] and res["faces_blurred"] is False


def test_signage_says_only_what_camtrack_does(app, client):
    reg, h, cam = _shop(client, "sign@example.com")
    d = client.get("/api/compliance/dpdp-pack", headers=h).get_json()
    assert "30 days" in d["signage_text"] and "can miss some faces" in d["signage_text"]
    assert "does not recognise faces" in d["employee_notice"]
    org = db.session.get(Organization, reg["user"]["organization_id"])
    org.privacy_blur_default = False
    db.session.commit()
    assert "blurred" not in client.get("/api/compliance/dpdp-pack", headers=h).get_json()["signage_text"]


def test_emergency_links_are_short_lived_and_audited(app, client):
    reg, h, cam = _shop(client, "emerg@example.com")
    for bad in (0, 241, 100000, "x"):
        assert client.post("/api/clearcam/emergency-share", headers=h, json={"camera_id": cam["id"], "ttl_minutes": bad}).status_code == 400
    r = client.post("/api/clearcam/emergency-share", headers=h, json={"camera_id": cam["id"], "ttl_minutes": 240})
    assert r.status_code == 200 and r.get_json()["ttl_minutes"] == 240
    assert AuditLog.query.filter_by(action="EMERGENCY_LINK_CREATED").count() == 1
    assert client.get(r.get_json()["share_url"]).status_code == 200
