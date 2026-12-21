"""End-to-end tests for Phase 2: Daily Owner Report, Leakage Score, Highlights Reel MP4, and SHA-256 Evidence Pack."""

import io
import json
import zipfile
import cv2
import numpy as np


def _make_jpeg_bytes() -> bytes:
    img = np.full((120, 160, 3), 80, dtype=np.uint8)
    cv2.rectangle(img, (30, 30), (110, 90), (0, 200, 120), -1)
    _, buf = cv2.imencode(".jpg", img)
    return buf.tobytes()


def test_phase2_reports_reel_and_evidence_isolation(client):
    org_a = client.post(
        "/api/auth/register",
        json={"organization_name": "Mart A", "name": "Owner A", "email": "a@mart.com", "password": "password123"},
    ).get_json()
    org_b = client.post(
        "/api/auth/register",
        json={"organization_name": "Mart B", "name": "Owner B", "email": "b@mart.com", "password": "password123"},
    ).get_json()

    hdr_a = {"Authorization": f"Bearer {org_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {org_b['access_token']}"}

    cam = client.post("/api/cameras", headers=hdr_a, json={"name": "Counter", "rtsp_url": "rtsp://localhost:8554/test"}).get_json()
    agent = client.post("/api/edge-agents", headers=hdr_a, json={"name": "Box A"}).get_json()

    ev = client.post(
        "/api/edge/events",
        headers={"X-API-Key": agent["api_key"]},
        data={
            "payload": json.dumps({"camera_id": cam["id"], "type": "intrusion", "severity": "high"}),
            "snapshot": (io.BytesIO(_make_jpeg_bytes()), "snap.jpg"),
            "clip": (io.BytesIO(b"\x00\x00\x00\x18ftypmp42clipdata"), "clip.mp4"),
        },
        content_type="multipart/form-data",
    ).get_json()["event"]

    # 1. Daily Owner Report
    rep_res = client.get("/api/reports/daily", headers=hdr_a)
    assert rep_res.status_code == 200
    rep = rep_res.get_json()["report"]
    assert rep["organization_name"] == "Mart A"
    assert rep["event_summary"]["total_24h"] == 1
    # No rupee value is invented for camera events
    assert "estimated_rupees_protected" not in rep["event_summary"]

    # 2. Event-cause counts (money only from POS data)
    leak_res = client.get("/api/reports/leakage-score", headers=hdr_a)
    assert leak_res.status_code == 200
    leak = leak_res.get_json()
    assert leak["events_24h"] == 1
    assert leak["top_causes"][0]["count"] == 1
    assert leak["pos_exceptions_rupees"] == 0

    # 3. 60s Highlights Reel MP4
    reel_res = client.get("/api/reports/highlights-reel", headers=hdr_a)
    assert reel_res.status_code == 200
    assert reel_res.mimetype == "video/mp4"
    assert len(reel_res.data) > 500

    # 4. Tamper-proof Evidence Pack ZIP + SHA-256 + Audit Log
    zip_res = client.get(f"/api/events/{ev['id']}/evidence-pack", headers=hdr_a)
    assert zip_res.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zip_res.data), "r") as zf:
        assert {"event.json", "snapshot.jpg", "clip.mp4", "manifest.sha256", "chain_of_custody.txt"}.issubset(
            set(zf.namelist())
        )

    logs = client.get("/api/audit-logs", headers=hdr_a).get_json()["audit_logs"]
    assert any(l["action"] == "EXPORT_EVIDENCE_PACK" for l in logs)

    # 5. Cross-org evidence pack blocked
    assert client.get(f"/api/events/{ev['id']}/evidence-pack", headers=hdr_b).status_code == 404
