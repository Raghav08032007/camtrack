"""End-to-end tests for Phase 7: Security Posture Status, HTTP Security Headers, and Custom Business Rules."""


def test_phase7_security_status_headers_and_custom_rules(client):
    org_a = client.post(
        "/api/auth/register",
        json={"organization_name": "MNC Corp", "name": "CISO", "email": "ciso@mnc.com", "password": "password123"},
    ).get_json()
    org_b = client.post(
        "/api/auth/register",
        json={"organization_name": "Other Shop", "name": "Owner", "email": "other@shop.com", "password": "password123"},
    ).get_json()

    hdr_a = {"Authorization": f"Bearer {org_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {org_b['access_token']}"}

    # 1. Security Status & HTTP Headers
    sec_res = client.get("/api/security/status", headers=hdr_a)
    assert sec_res.status_code == 200
    assert sec_res.headers.get("X-Content-Type-Options") == "nosniff"
    assert sec_res.headers.get("X-Frame-Options") == "DENY"
    sec_data = sec_res.get_json()
    assert "security_score" not in sec_data                       # no score invented from a few settings
    assert sec_data["checks_passed"] == sum(c["status"] == "PASS" for c in sec_data["checks"])
    assert sec_data["checks_total"] == len(sec_data["checks"])
    assert any(c["id"] == "fernet" and c["status"] == "PASS" for c in sec_data["checks"])
    assert any(c["id"] == "headers" and c["status"] == "PASS" for c in sec_data["checks"])   # read off a real response
    assert not any(c["id"] == "tenant" for c in sec_data["checks"])  # cannot be checked live, so not claimed

    # 2. Custom Business Rule Builder
    rule_res = client.post(
        "/api/custom-rules",
        headers=hdr_a,
        json={"name": "Vault Door Watch", "kpi_label": "Vault Access", "trigger_type": "intrusion", "rupee_impact": 1200},
    )
    assert rule_res.status_code == 201
    rule_id = rule_res.get_json()["id"]

    assert len(client.get("/api/custom-rules", headers=hdr_a).get_json()["rules"]) == 1

    # 3. Cross-org isolation on custom rules
    assert client.get("/api/custom-rules", headers=hdr_b).get_json()["rules"] == []
    assert client.delete(f"/api/custom-rules/{rule_id}", headers=hdr_b).status_code == 404
    assert client.delete(f"/api/custom-rules/{rule_id}", headers=hdr_a).status_code == 200
