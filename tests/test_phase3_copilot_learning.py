"""End-to-end tests for Phase 3: Ask Your Shop Copilot, Cross-Org Isolation, and Per-Site Precision Learning."""


def test_phase3_copilot_and_per_site_learning(client):
    org_a = client.post(
        "/api/auth/register",
        json={"organization_name": "Shop A", "name": "Owner A", "email": "shopa@test.com", "password": "password123"},
    ).get_json()
    org_b = client.post(
        "/api/auth/register",
        json={"organization_name": "Shop B", "name": "Owner B", "email": "shopb@test.com", "password": "password123"},
    ).get_json()

    hdr_a = {"Authorization": f"Bearer {org_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {org_b['access_token']}"}

    cam = client.post("/api/cameras", headers=hdr_a, json={"name": "Back Door", "rtsp_url": "rtsp://localhost:8554/test"}).get_json()
    agent = client.post("/api/edge-agents", headers=hdr_a, json={"name": "Edge A"}).get_json()

    e1 = client.post(
        "/api/edge/events",
        headers={"X-API-Key": agent["api_key"]},
        json={"camera_id": cam["id"], "type": "intrusion", "severity": "high"},
    ).get_json()["event"]
    e2 = client.post(
        "/api/edge/events",
        headers={"X-API-Key": agent["api_key"]},
        json={"camera_id": cam["id"], "type": "line", "severity": "medium"},
    ).get_json()["event"]
    e3 = client.post(
        "/api/edge/events",
        headers={"X-API-Key": agent["api_key"]},
        json={"camera_id": cam["id"], "type": "intrusion", "severity": "high"},
    ).get_json()["event"]

    # 1. Copilot finds Org A's intrusion events
    ask_a = client.post("/api/copilot/ask", headers=hdr_a, json={"question": "Show intrusion at Back Door"})
    assert ask_a.status_code == 200
    body_a = ask_a.get_json()
    assert len(body_a["matched_events"]) == 3 or len(body_a["matched_events"]) >= 2
    assert "₹" in body_a["answer"]

    # 2. Org B's Copilot CANNOT see Org A's events
    ask_b = client.post("/api/copilot/ask", headers=hdr_b, json={"question": "Show intrusion"})
    assert ask_b.status_code == 200
    assert ask_b.get_json()["matched_events"] == []
    assert ask_b.get_json()["searched_count"] == 0

    # 3. Per-site learning precision from 👍/👎 feedback (2 up, 1 down -> 66.7% -> tuning advice)
    client.patch(f"/api/events/{e1['id']}/feedback", headers=hdr_a, json={"feedback": "up"})
    client.patch(f"/api/events/{e2['id']}/feedback", headers=hdr_a, json={"feedback": "up"})
    client.patch(f"/api/events/{e3['id']}/feedback", headers=hdr_a, json={"feedback": "down"})

    prec = client.get("/api/learning/precision", headers=hdr_a).get_json()
    assert prec["rated_events"] == 3
    assert prec["useful"] == 2
    assert prec["false_alarms"] == 1
    assert prec["precision_pct"] == 66.7
    assert "threshold" in prec["tuning_recommendation"].lower()
