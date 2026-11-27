"""Tests for JWT auth and strict cross-organization tenant isolation."""


def _register(client, org_name: str, email: str):
    res = client.post(
        "/api/auth/register",
        json={
            "organization_name": org_name,
            "name": "Owner",
            "email": email,
            "password": "password123",
        },
    )
    assert res.status_code == 201
    return res.get_json()


def test_auth_register_login_refresh_me(client):
    reg = _register(client, "Org One", "one@example.com")
    assert reg["user"]["role"] == "owner"

    login_res = client.post("/api/auth/login", json={"email": "one@example.com", "password": "password123"})
    assert login_res.status_code == 200
    tokens = login_res.get_json()

    me_res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me_res.status_code == 200
    assert me_res.get_json()["organization"]["name"] == "Org One"

    ref_res = client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {tokens['refresh_token']}"})
    assert ref_res.status_code == 200
    assert "access_token" in ref_res.get_json()


def test_cross_organization_data_access_is_impossible(client):
    org_a = _register(client, "Org Alpha", "alpha@example.com")
    org_b = _register(client, "Org Beta", "beta@example.com")

    hdr_a = {"Authorization": f"Bearer {org_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {org_b['access_token']}"}

    # Org A creates a camera, zone, edge agent, and event
    cam_res = client.post(
        "/api/cameras",
        headers=hdr_a,
        json={"name": "Alpha Cam", "rtsp_url": "rtsp://admin:secret@192.168.1.10:554/stream1"},
    )
    assert cam_res.status_code == 201
    cam_id = cam_res.get_json()["id"]
    assert "secret" not in cam_res.get_json()["rtsp_url"]

    zone_res = client.post(
        f"/api/cameras/{cam_id}/zones",
        headers=hdr_a,
        json={
            "name": "Alpha Zone",
            "type": "intrusion",
            "polygon_json": [{"x": 0.1, "y": 0.1}, {"x": 0.8, "y": 0.1}, {"x": 0.8, "y": 0.8}],
        },
    )
    assert zone_res.status_code == 201
    zone_id = zone_res.get_json()["id"]

    agent_res = client.post("/api/edge-agents", headers=hdr_a, json={"name": "Alpha Box"})
    assert agent_res.status_code == 201
    api_key_a = agent_res.get_json()["api_key"]

    evt_res = client.post(
        "/api/edge/events",
        headers={"X-API-Key": api_key_a},
        json={"camera_id": cam_id, "type": "intrusion", "severity": "high"},
    )
    assert evt_res.status_code == 201
    evt_id = evt_res.get_json()["event"]["id"]

    # Org B cannot see or mutate ANY of Org A's resources
    assert client.get("/api/cameras", headers=hdr_b).get_json()["cameras"] == []
    assert client.get(f"/api/cameras/{cam_id}", headers=hdr_b).status_code == 404
    assert client.delete(f"/api/cameras/{cam_id}", headers=hdr_b).status_code == 404
    assert client.get(f"/api/cameras/{cam_id}/zones", headers=hdr_b).status_code == 404
    assert client.delete(f"/api/zones/{zone_id}", headers=hdr_b).status_code == 404
    assert client.get("/api/events", headers=hdr_b).get_json()["events"] == []
    assert client.get(f"/api/events/{evt_id}", headers=hdr_b).status_code == 404
    assert client.patch(f"/api/events/{evt_id}/feedback", headers=hdr_b, json={"feedback": "up"}).status_code == 404
