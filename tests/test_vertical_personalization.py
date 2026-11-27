"""End-to-end tests for per-business Vertical Personalization Packs."""


def test_vertical_personalization_packs_and_zone_seeding(client):
    reg = client.post(
        "/api/auth/register",
        json={"organization_name": "Metro Warehouse", "name": "Owner", "email": "wh@test.com", "password": "password123"},
    ).get_json()
    hdr = {"Authorization": f"Bearer {reg['access_token']}"}
    cam = client.post("/api/cameras", headers=hdr, json={"name": "Dock 1", "rtsp_url": "rtsp://localhost:8554/test"}).get_json()

    v_list = client.get("/api/verticals", headers=hdr)
    assert v_list.status_code == 200
    assert len(v_list.get_json()["packs"]) == 10

    apply_res = client.put(
        "/api/verticals/apply",
        headers=hdr,
        json={"business_type": "warehouse", "camera_id": cam["id"]},
    )
    assert apply_res.status_code == 200
    body = apply_res.get_json()
    assert body["organization"]["business_type"] == "warehouse"
    assert body["pack"]["wow_feature"] == "Dispatch Proof Clips & Truck Detention Clock"
    assert len(body["created_zones"]) == 2
