"""Phase 3 & 4 hardening tests: NL rule proposal, safety rejections, and POS-to-counter correlation."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4


def _register(client, email):
    res = client.post(
        "/api/auth/register",
        json={"organization_name": email, "name": "Owner", "email": email, "password": "password123"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def test_rule_proposal_maps_supported_requirements_and_rejects_disallowed(client):
    h = _register(client, "propose-owner@example.com")

    # 1. Wait time in minutes -> longest_wait_seconds = 120
    r1 = client.post(
        "/api/operational/rules/propose",
        headers=h,
        json={"requirement": "Alert me when customers wait longer than 2 minutes"},
    )
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["supported"] is True
    assert d1["metric"] == "longest_wait_seconds"
    assert d1["threshold"] == 120

    # 2. Queue depth
    r2 = client.post(
        "/api/operational/rules/propose",
        headers=h,
        json={"requirement": "Notify if queue has more than 5 people waiting"},
    )
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert d2["metric"] == "queue_depth"
    assert d2["threshold"] == 5

    # 3. Uncovered counter
    r3 = client.post(
        "/api/operational/rules/propose",
        headers=h,
        json={"requirement": "Alert when no staff are at the counter while queue is waiting"},
    )
    assert r3.status_code == 200
    assert r3.get_json()["metric"] == "uncovered_queue"

    # 4. Walk-away / missed service (clamped to max=1 per-journey event)
    r4 = client.post(
        "/api/operational/rules/propose",
        headers=h,
        json={"requirement": "Track when a customer walks away without service"},
    )
    assert r4.status_code == 200
    d4 = r4.get_json()
    assert d4["metric"] == "exit_before_service_zone"
    assert d4["threshold"] == 1

    # 5. Disallowed: face recognition, employee scoring, weapon detection
    for bad in [
        "Use face recognition to identify returning VIPs",
        "Give a productivity score to each worker on shift",
        "Detect weapons or knives at the entrance",
    ]:
        rb = client.post("/api/operational/rules/propose", headers=h, json={"requirement": bad})
        assert rb.status_code == 422
        db = rb.get_json()
        assert db["supported"] is False
        assert "rejected_category" in db


def test_pos_order_counter_correlation_e2e_and_tenant_isolation(client):
    h1 = _register(client, "corr-owner1@example.com")
    h2 = _register(client, "corr-owner2@example.com")

    cam_res = client.post(
        "/api/cameras",
        headers=h1,
        json={"name": "Cashier Cam", "rtsp_url": "rtsp://127.0.0.1:8554/cashier"},
    )
    assert cam_res.status_code == 201
    cam = cam_res.get_json()
    cam_id = cam["id"]
    site_id = cam["site_id"]

    z_res = client.post(
        f"/api/cameras/{cam_id}/zones",
        headers=h1,
        json={
            "type": "queue",
            "name": "queue",
            "polygon_json": [{"x": 0, "y": 0}, {"x": 0.4, "y": 0}, {"x": 0.4, "y": 1}, {"x": 0, "y": 1}],
        },
    )
    assert z_res.status_code == 201, z_res.get_json()
    zone_id = z_res.get_json()["id"]

    # Create an edge agent so we can post real service_observation events
    agent_res = client.post("/api/edge-agents", headers=h1, json={"name": "Shop Edge"})
    assert agent_res.status_code == 201
    agent_headers = {"X-API-Key": agent_res.get_json()["api_key"]}

    now = datetime.now(timezone.utc).replace(microsecond=0)
    t_matched = (now - timedelta(minutes=10)).isoformat()
    t_unmatched = (now - timedelta(minutes=5)).isoformat()

    # Post one service_observation at t_matched with counter_zone_people=1,
    # and one at t_unmatched with counter_zone_people=0
    for ts, counter_people in [(t_matched, 1), (t_unmatched, 0)]:
        ev_res = client.post(
            "/api/edge/events",
            headers=agent_headers,
            json={
                "camera_id": cam_id,
                "source_uid": str(uuid4()),
                "type": "service_observation",
                "severity": "info",
                "occurred_at": ts,
                "meta_json": {
                    "source": "edge_onnx",
                    "schema": "service_flow_v1",
                    "zone_id": zone_id,
                    "queue_depth": 1,
                    "longest_wait_seconds": 25,
                    "counter_zone_people": counter_people,
                },
            },
        )
        assert ev_res.status_code == 201, ev_res.get_json()

    # Import two POS orders matching those two timestamps
    csv_text = (
        "order_id,accepted_at,delivered_at\n"
        f"ORD-101,{(now - timedelta(minutes=12)).isoformat()},{t_matched}\n"
        f"ORD-102,{(now - timedelta(minutes=7)).isoformat()},{t_unmatched}\n"
    )
    imp_res = client.post(
        "/api/operational/orders/import",
        headers=h1,
        json={"site_id": site_id, "csv_text": csv_text},
    )
    assert imp_res.status_code == 201

    # Correlation endpoint returns 1 matched and 1 needs_review
    corr_res = client.get(f"/api/operational/correlation?camera_id={cam_id}", headers=h1)
    assert corr_res.status_code == 200
    corr = corr_res.get_json()
    assert corr["total_orders"] == 2
    assert corr["matched_count"] == 1
    assert corr["needs_review_count"] == 1
    assert corr["matched_orders"][0]["order_id"] == "ORD-101"
    assert corr["needs_review_orders"][0]["order_id"] == "ORD-102"
    assert "does not identify individual staff" in corr["note"]

    # Tenant isolation: org 2 cannot view org 1's correlation
    iso_res = client.get(f"/api/operational/correlation?camera_id={cam_id}", headers=h2)
    assert iso_res.status_code == 404
