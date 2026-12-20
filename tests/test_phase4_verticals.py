"""End-to-end tests for Phase 4: Retail Queue Walk-Away, Factory PPE Safety, Warehouse ALPR, ONVIF, and Privacy Blur."""


def test_phase4_vertical_packs_and_privacy_isolation(client):
    org_a = client.post(
        "/api/auth/register",
        json={"organization_name": "Retail A", "name": "Owner A", "email": "reta@test.com", "password": "password123"},
    ).get_json()
    org_b = client.post(
        "/api/auth/register",
        json={"organization_name": "Retail B", "name": "Owner B", "email": "retb@test.com", "password": "password123"},
    ).get_json()

    hdr_a = {"Authorization": f"Bearer {org_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {org_b['access_token']}"}

    cam = client.post("/api/cameras", headers=hdr_a, json={"name": "Gate Cam", "rtsp_url": "rtsp://localhost:8554/test"}).get_json()
    cam_id = cam["id"]

    # 1. Retail Queue Walk-Away Counter
    q_res = client.post(f"/api/cameras/{cam_id}/queue-check", headers=hdr_a, json={"simulate_queue": True})
    assert q_res.status_code == 201
    q_data = q_res.get_json()
    assert q_data["queue_metrics"]["walkaway_count"] == 2
    assert q_data["queue_metrics"]["estimated_lost_rupees"] == 500
    assert client.get(q_data["event"]["snapshot_url"]).status_code == 401
    assert client.get(q_data["event"]["snapshot_url"], headers=hdr_a).status_code == 200
    assert client.get(q_data["event"]["snapshot_url"], headers=hdr_b).status_code == 404

    # 2. Factory PPE Safety Check (missing -> ppe_violation, present -> safety_ok)
    s_fail = client.post(
        f"/api/cameras/{cam_id}/safety-check",
        headers=hdr_a,
        json={"simulate_safety": True, "missing_ppe": True},
    )
    assert s_fail.status_code == 201
    assert s_fail.get_json()["safety"]["ppe_detected"] is False
    assert s_fail.get_json()["event"]["type"] == "ppe_violation"

    s_ok = client.post(
        f"/api/cameras/{cam_id}/safety-check",
        headers=hdr_a,
        json={"simulate_safety": True, "missing_ppe": False},
    )
    assert s_ok.status_code == 201
    assert s_ok.get_json()["safety"]["ppe_detected"] is True
    assert s_ok.get_json()["event"]["type"] == "safety_ok"

    # 3. Warehouse ALPR Plate Locator & ONVIF LAN Discovery
    alpr = client.post("/api/tools/alpr-ocr", headers=hdr_a, json={"sample_text": "MH 12 AB 9999"})
    assert alpr.status_code == 200
    assert alpr.get_json()["candidates_found"] >= 1

    onvif = client.post("/api/cameras/onvif-discover", headers=hdr_a, json={"timeout_seconds": 0.5})
    assert onvif.status_code == 200
    assert onvif.get_json()["probe_sent"] is True

    # 4. Cross-org isolation on vertical checks
    assert client.post(f"/api/cameras/{cam_id}/queue-check", headers=hdr_b, json={"simulate_queue": True}).status_code == 404
    assert client.post(f"/api/cameras/{cam_id}/safety-check", headers=hdr_b, json={"simulate_safety": True}).status_code == 404
