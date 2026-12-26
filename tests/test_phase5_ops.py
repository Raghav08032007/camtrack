"""End-to-end tests for Phase 5: POS Exception Matching, AI SOP Spot Checks, and Multi-Branch Benchmarks."""

from tests.fixtures import synthetic_frames as sf

def test_phase5_pos_sop_benchmarks_and_isolation(client):
    org_a = client.post(
        "/api/auth/register",
        json={"organization_name": "Chain A", "name": "Owner A", "email": "chaina@test.com", "password": "password123"},
    ).get_json()
    org_b = client.post(
        "/api/auth/register",
        json={"organization_name": "Chain B", "name": "Owner B", "email": "chainb@test.com", "password": "password123"},
    ).get_json()

    hdr_a = {"Authorization": f"Bearer {org_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {org_b['access_token']}"}

    cam = client.post("/api/cameras", headers=hdr_a, json={"name": "POS Cam", "rtsp_url": "rtsp://localhost:8554/test"}).get_json()
    agent = client.post("/api/edge-agents", headers=hdr_a, json={"name": "Box A"}).get_json()

    # An unrelated camera event no longer counts as a "match" (Phase 9): bills are checked against the
    # counter cameras' service-flow samples, and this site has no counter zones, so nothing can be checked.
    client.post(
        "/api/edge/events",
        headers={"X-API-Key": agent["api_key"]},
        json={"camera_id": cam["id"], "type": "intrusion", "severity": "medium"},
    )

    # 1. POS CSV import (older URL, now the Phase 9 bill check)
    csv_text = ("receipt_id,occurred_at,exception_type,amount_rupees\n"
                "INV-01,2026-12-20 14:03,void,350\nINV-02,2026-12-20 14:10,no_sale_drawer,500\n")
    pos_res = client.post("/api/pos/import", headers=hdr_a, json={"csv_text": csv_text})
    assert pos_res.status_code == 201
    pos_body = pos_res.get_json()
    assert pos_body["imported"] == 2
    assert {e["check_state"] for e in pos_body["exceptions"]} == {"no_video"}
    assert all(e["matched_event_id"] is None for e in pos_body["exceptions"])

    pos_list = client.get("/api/pos/exceptions", headers=hdr_a).get_json()
    assert pos_list["total_rupees"] == 850.0
    assert pos_list["matched_count"] == 0

    # 2. SOP Spot Check (open + bright -> pass; closed + bright -> fail)
    sc_pass = client.post(
        "/api/spot-checks/run",
        headers=hdr_a,
        json={"camera_id": cam["id"], "check_name": "Morning Open", "expected_state": "open", "image_b64": sf.to_b64(sf.flat_frame(165))},
    )
    assert sc_pass.status_code == 201
    assert sc_pass.get_json()["spot_check"]["status"] == "pass"

    sc_fail = client.post(
        "/api/spot-checks/run",
        headers=hdr_a,
        json={"camera_id": cam["id"], "check_name": "Night Lights", "expected_state": "closed", "image_b64": sf.to_b64(sf.flat_frame(165))},
    )
    assert sc_fail.status_code == 201
    assert sc_fail.get_json()["spot_check"]["status"] == "fail"

    # 3. Multi-Branch Site Benchmarks
    bench = client.get("/api/benchmarks/sites", headers=hdr_a).get_json()["benchmarks"]
    assert len(bench) == 1
    assert bench[0]["sop_pass_pct"] == 50.0
    assert bench[0]["pos_exceptions_rupees"] == 850.0

    # 4. Cross-org isolation
    assert client.get("/api/pos/exceptions", headers=hdr_b).get_json()["exceptions"] == []
    assert client.get("/api/spot-checks", headers=hdr_b).get_json()["spot_checks"] == []
    assert client.post("/api/spot-checks/run", headers=hdr_b, json={"camera_id": cam["id"], "image_b64": sf.to_b64(sf.flat_frame(165))}).status_code == 404
