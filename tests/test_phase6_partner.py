"""End-to-end tests for Phase 6: One-QR Installer Portal, WhatsApp Utility Preview, and Public Pricing."""


def test_phase6_installer_qr_whatsapp_pricing_and_isolation(client):
    org_a = client.post(
        "/api/auth/register",
        json={"organization_name": "Partner A", "name": "Owner A", "email": "pa@test.com", "password": "password123"},
    ).get_json()
    org_b = client.post(
        "/api/auth/register",
        json={"organization_name": "Partner B", "name": "Owner B", "email": "pb@test.com", "password": "password123"},
    ).get_json()

    hdr_a = {"Authorization": f"Bearer {org_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {org_b['access_token']}"}

    # 1. One-QR Installer Onboarding
    qr_res = client.post(
        "/api/installer/qr",
        headers=hdr_a,
        json={"installer_name": "Suresh Dealers", "commission_pct": 25.0, "base_url": "http://localhost:5173"},
    )
    assert qr_res.status_code == 201
    qr_body = qr_res.get_json()
    assert "<svg" in qr_body["qr_svg"]
    assert "installer_token=" in qr_body["onboarding_url"]
    assert qr_body["installer"]["commission_pct"] == 25.0

    # Cross-org isolation: Org B cannot see Org A's installer tokens
    assert len(client.get("/api/installer/tokens", headers=hdr_a).get_json()["tokens"]) == 1
    assert client.get("/api/installer/tokens", headers=hdr_b).get_json()["tokens"] == []

    # 2. WhatsApp Utility Preview (EN / TA / HI)
    for lang, expected_word in [("en", "Morning Report"), ("ta", "காலை அறிக்கை"), ("hi", "सुबह की रिपोर्ट")]:
        wa = client.get(f"/api/reports/whatsapp-preview?lang={lang}", headers=hdr_a)
        assert wa.status_code == 200
        assert wa.get_json()["template_category"] == "UTILITY"
        assert expected_word in wa.get_json()["message"]

    # 3. Public Pricing (no auth required)
    pr = client.get("/api/public/pricing")
    assert pr.status_code == 200
    assert pr.get_json()["prices_set"] is False and pr.get_json()["plans"] == []  # Phase 12: no prices in code
