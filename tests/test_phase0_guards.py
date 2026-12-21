"""Phase 0 guards: cloud-AI egress needs opt-in, measured inputs are never invented."""

import base64

from tests.fixtures import synthetic_frames as sf


def _register(client, tag):
    r = client.post("/api/auth/register", json={
        "organization_name": f"Org {tag}", "name": "Owner", "email": f"{tag}@guard.test", "password": "password123",
    }).get_json()
    return {"Authorization": f"Bearer {r['access_token']}"}


def _camera(client, hdr):
    site = client.post("/api/sites", headers=hdr, json={"name": "Shop"}).get_json()
    return client.post("/api/cameras", headers=hdr, json={
        "site_id": site["id"], "name": "Counter", "rtsp_url": "rtsp://192.0.2.10:554/s1",
    }).get_json()["id"]


def test_clearcam_image_egress_requires_cloud_ai_opt_in_and_is_audited(client):
    hdr = _register(client, "egress")
    img = base64.b64encode(b"\xff\xd8\xff\xe0fakejpeg").decode()

    for path, body in (("/api/clearcam/vlm-summarize", {"image_base64": img, "event_type": "intrusion"}),
                       ("/api/clearcam/visual-search", {"query": "person", "image_base64": img})):
        r = client.post(path, headers=hdr, json=body)
        assert r.status_code == 403, path
        assert r.get_json()["reason_code"] == "CLOUD_AI_OPT_IN_REQUIRED"

    # Text-only search never leaves the site and needs no opt-in.
    assert client.post("/api/clearcam/visual-search", headers=hdr, json={"query": "person"}).status_code == 200

    client.patch("/api/org/cloud-ai-opt-in", headers=hdr, json={"cloud_ai_opt_in": True})
    r = client.post("/api/clearcam/vlm-summarize", headers=hdr, json={"image_base64": img, "event_type": "intrusion"})
    assert r.status_code == 200
    logs = client.get("/api/audit-logs", headers=hdr).get_json()["audit_logs"]
    assert any(l["action"] == "cloud_ai_frame_egress" for l in logs)


def test_missing_measurements_return_400_not_defaults(client):
    hdr = _register(client, "inputs")
    cam = _camera(client, hdr)
    cases = [
        (f"/api/cameras/{cam}/cash-drawer-check", {}, "drawer_opened"),
        (f"/api/cameras/{cam}/rush-hour-check", {"active_staff": 2}, "waiting_load"),
        (f"/api/cameras/{cam}/cold-storage-check", {}, "door_open_seconds"),
        (f"/api/cameras/{cam}/dwell-check", {"purchased_count": 1}, "dwell_seconds"),
        ("/api/industrial/forklift-proximity", {}, "forklift_xy"),
        ("/api/industrial/dock-detention", {}, "truck_wait_minutes"),
        ("/api/industrial/ppe-audit", {}, "workers_checked"),
        ("/api/clearcam/staff-filter", {}, "detections"),
        ("/api/clearcam/emergency-share", {}, "camera_id"),
    ]
    for path, body, field in cases:
        r = client.post(path, headers=hdr, json=body)
        assert r.status_code == 400, (path, r.status_code)
        data = r.get_json()
        assert data["reason_code"] == "MISSING_INPUT" and data["field"] == field, (path, data)


def test_alpr_requires_a_real_image(client):
    hdr = _register(client, "alpr")
    assert client.post("/api/tools/alpr-ocr", headers=hdr, json={}).status_code == 400
    ok = client.post("/api/tools/alpr-ocr", headers=hdr, json={"image_b64": sf.to_b64(sf.generate_sample_plate_image())})
    assert ok.status_code == 200


def test_industrial_readings_are_not_attached_to_a_guessed_camera(client):
    hdr = _register(client, "guess")
    _camera(client, hdr)
    r = client.post("/api/industrial/fire-exit-check", headers=hdr, json={"obstruction_pct": 80}).get_json()
    assert r["fire_exit_blocked"] is True
    assert "event_id" not in r  # no camera_id given -> no event on an arbitrary camera


def test_emergency_share_rejects_another_orgs_camera(client):
    hdr_a = _register(client, "sharea")
    hdr_b = _register(client, "shareb")
    cam_a = _camera(client, hdr_a)
    assert client.post("/api/clearcam/emergency-share", headers=hdr_b, json={"camera_id": cam_a}).status_code == 404
    assert client.post("/api/clearcam/emergency-share", headers=hdr_a, json={"camera_id": cam_a}).status_code == 200


def test_no_data_is_reported_as_null_not_100_percent(client):
    hdr = _register(client, "nodata")
    assert client.get("/api/learning/precision", headers=hdr).get_json()["precision_pct"] is None
    assert client.get("/api/spot-checks", headers=hdr).get_json()["pass_rate_pct"] is None
    summary = client.get("/api/reports/summary?period=daily", headers=hdr).get_json()
    assert summary["metrics"]["sop_pass_pct"] is None
    assert "rupees_protected" not in summary["metrics"]
