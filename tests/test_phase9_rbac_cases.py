"""End-to-end tests for Phase 9: MNC RBAC Enforcement and Incident Case Management."""


def test_phase9_rbac_and_incident_cases(client):
    org_a = client.post(
        "/api/auth/register",
        json={"organization_name": "MNC Alpha", "name": "Owner", "email": "own@mnc.com", "password": "password123"},
    ).get_json()
    org_b = client.post(
        "/api/auth/register",
        json={"organization_name": "MNC Beta", "name": "Other", "email": "other@mnc.com", "password": "password123"},
    ).get_json()

    hdr_owner = {"Authorization": f"Bearer {org_a['access_token']}"}
    hdr_other_org = {"Authorization": f"Bearer {org_b['access_token']}"}

    # 1. Owner invites manager and installer
    m_res = client.post(
        "/api/users/invite",
        headers=hdr_owner,
        json={"name": "Mgr", "email": "mgr@mnc.com", "password": "password123", "role": "manager"},
    )
    assert m_res.status_code == 201

    i_res = client.post(
        "/api/users/invite",
        headers=hdr_owner,
        json={"name": "Inst", "email": "inst@mnc.com", "password": "password123", "role": "installer"},
    )
    assert i_res.status_code == 201

    assert len(client.get("/api/users", headers=hdr_owner).get_json()["users"]) == 3

    # 2. Installer role is blocked from inviting users, listing users, and billing (403)
    inst_tok = client.post("/api/auth/login", json={"email": "inst@mnc.com", "password": "password123"}).get_json()["access_token"]
    hdr_inst = {"Authorization": f"Bearer {inst_tok}"}
    assert client.get("/api/users", headers=hdr_inst).status_code == 403
    assert client.post("/api/users/invite", headers=hdr_inst, json={"name": "X", "email": "x@mnc.com", "password": "password123"}).status_code == 403
    assert client.post("/api/billing/create-order", headers=hdr_inst, json={"plan_id": "starter", "cameras": 1}).status_code == 403

    # 3. Manager creates & resolves an Incident Case from an event
    mgr_tok = client.post("/api/auth/login", json={"email": "mgr@mnc.com", "password": "password123"}).get_json()["access_token"]
    hdr_mgr = {"Authorization": f"Bearer {mgr_tok}"}

    cam = client.post("/api/cameras", headers=hdr_owner, json={"name": "Dock", "rtsp_url": "rtsp://localhost:8554/test"}).get_json()
    agent = client.post("/api/edge-agents", headers=hdr_owner, json={"name": "Edge"}).get_json()
    evt = client.post("/api/edge/events", headers={"X-API-Key": agent["api_key"]}, json={"camera_id": cam["id"], "type": "intrusion", "severity": "high"}).get_json()["event"]

    c_res = client.post("/api/cases", headers=hdr_mgr, json={"event_id": evt["id"], "priority": "high"})
    assert c_res.status_code == 201
    case_id = c_res.get_json()["case"]["id"]

    u_res = client.patch(
        f"/api/cases/{case_id}",
        headers=hdr_mgr,
        json={"status": "resolved", "assigned_to": "mgr@mnc.com", "resolution_notes": "Verified false alarm with guard"},
    )
    assert u_res.status_code == 200
    assert u_res.get_json()["case"]["status"] == "resolved"

    # 4. Cross-org isolation on cases
    assert client.get("/api/cases", headers=hdr_other_org).get_json()["cases"] == []
    assert client.patch(f"/api/cases/{case_id}", headers=hdr_other_org, json={"status": "open"}).status_code == 404
