"""End-to-end tests for Phase 8: Multi-Level Executive Summarizer and Camera Placement Coach."""


def test_phase8_summary_and_placement_coach(client):
    reg = client.post(
        "/api/auth/register",
        json={"organization_name": "Peak Mart", "name": "Owner", "email": "peak@mart.com", "password": "password123"},
    ).get_json()
    hdr = {"Authorization": f"Bearer {reg['access_token']}"}
    cam = client.post("/api/cameras", headers=hdr, json={"name": "Home Cam", "rtsp_url": "rtsp://localhost:8554/test"}).get_json()
    agent = client.post("/api/edge-agents", headers=hdr, json={"name": "Home Edge"}).get_json()

    client.post(
        "/api/edge/events",
        headers={"X-API-Key": agent["api_key"]},
        json={"camera_id": cam["id"], "type": "intrusion", "severity": "high"},
    )

    # 1. Multi-level summary (JSON + CSV)
    for period in ("shift", "daily", "weekly"):
        res = client.get(f"/api/reports/summary?period={period}", headers=hdr)
        assert res.status_code == 200
        body = res.get_json()
        assert body["metrics"]["total_events"] == 1
        assert "Peak Mart" in body["narrative"]

    csv_res = client.get("/api/reports/summary?period=weekly&format=csv", headers=hdr)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.mimetype
    assert b"Event ID,Camera,Type,Severity" in csv_res.data

    # 2. Camera Placement Coach (good vs glare vs dark)
    good = client.post(f"/api/cameras/{cam['id']}/placement-coach", headers=hdr, json={"simulate_sample": True, "mode": "good"}).get_json()
    assert good["placement_score"] == 100
    assert good["verdict"] == "EXCELLENT"

    glare = client.post(f"/api/cameras/{cam['id']}/placement-coach", headers=hdr, json={"simulate_sample": True, "mode": "glare"}).get_json()
    assert glare["placement_score"] < 80
    assert any("glare" in a.lower() for a in glare["advice"])

    dark = client.post(f"/api/cameras/{cam['id']}/placement-coach", headers=hdr, json={"simulate_sample": True, "mode": "dark"}).get_json()
    assert dark["placement_score"] < 80
    assert any("dark" in a.lower() for a in dark["advice"])
