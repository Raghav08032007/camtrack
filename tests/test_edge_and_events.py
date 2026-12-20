"""Tests for edge ingestion (multipart snapshot+clip), heartbeat, 90s offline sweeper, and event filters."""

from datetime import datetime, timedelta, timezone
import io
import json

from backend.app.extensions import db
from backend.app.models import Camera
from backend.app.scheduler import mark_stale_cameras_offline


def test_edge_pipeline_events_feedback_and_offline_sweeper(app, client):
    reg = client.post(
        "/api/auth/register",
        json={"organization_name": "Edge Org", "name": "Owner", "email": "edge@example.com", "password": "password123"},
    ).get_json()
    hdr = {"Authorization": f"Bearer {reg['access_token']}"}

    cam = client.post("/api/cameras", headers=hdr, json={"name": "Dock Cam", "rtsp_url": "rtsp://localhost:8554/test"}).get_json()
    cam_id = cam["id"]

    agent = client.post("/api/edge-agents", headers=hdr, json={"name": "Box 1"}).get_json()
    api_key = agent["api_key"]

    # 1. Edge config returns decrypted URL for its own org
    cfg_res = client.get("/api/edge/config", headers={"X-API-Key": api_key})
    assert cfg_res.status_code == 200
    assert cfg_res.get_json()["cameras"][0]["rtsp_url"] == "rtsp://localhost:8554/test"

    # 2. Heartbeat marks camera online
    hb_res = client.post(
        "/api/edge/heartbeat",
        headers={"X-API-Key": api_key},
        json={"cameras": [{"camera_id": cam_id, "status": "online", "fps": 5.0, "resolution": "640x360"}]},
    )
    assert hb_res.status_code == 200
    assert client.get(f"/api/cameras/{cam_id}", headers=hdr).get_json()["status"] == "online"

    # 3. Multipart event upload with snapshot + clip
    ev_res = client.post(
        "/api/edge/events",
        headers={"X-API-Key": api_key},
        data={
            "payload": json.dumps({"camera_id": cam_id, "type": "intrusion", "severity": "high"}),
            "snapshot": (io.BytesIO(b"\xff\xd8\xff\xe0test-jpg"), "snap.jpg"),
            "clip": (io.BytesIO(b"\x00\x00\x00\x18ftypmp42test-mp4"), "clip.mp4"),
        },
        content_type="multipart/form-data",
    )
    assert ev_res.status_code == 201
    evt = ev_res.get_json()["event"]
    assert evt["snapshot_url"] and evt["clip_url"]

    # 4. Storage serves the uploaded snapshot and clip
    assert client.get(evt["snapshot_url"]).status_code == 401
    assert client.get(evt["snapshot_url"], headers=hdr).status_code == 200
    assert client.get(evt["clip_url"], headers=hdr).status_code == 200

    # 5. Event filtering & feedback
    listed = client.get(f"/api/events?camera_id={cam_id}&severity=high", headers=hdr).get_json()["events"]
    assert len(listed) == 1
    fb = client.patch(f"/api/events/{evt['id']}/feedback", headers=hdr, json={"feedback": "up"})
    assert fb.status_code == 200
    assert fb.get_json()["feedback"] == "up"

    # 6. Camera flips to offline when last_seen_at > 90 seconds ago
    with app.app_context():
        c_row = db.session.get(Camera, cam_id)
        c_row.last_seen_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=120)
        db.session.commit()

    flipped = mark_stale_cameras_offline(app)
    assert flipped == 1
    assert client.get(f"/api/cameras/{cam_id}", headers=hdr).get_json()["status"] == "offline"
