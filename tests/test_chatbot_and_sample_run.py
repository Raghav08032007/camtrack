"""E2E test: Requirement Chatbot proposal -> sample.mp4 real ONNX + ByteTrack + ServiceFlow -> live summary."""


def _register(client, email):
    res = client.post(
        "/api/auth/register",
        json={"organization_name": email, "name": "Owner", "email": email, "password": "password123"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def test_chatbot_requirement_to_sample_video_tracking_and_metrics_e2e(client):
    h1 = _register(client, "chatbot-e2e-1@example.com")
    h2 = _register(client, "chatbot-e2e-2@example.com")

    cam = client.post(
        "/api/cameras",
        headers=h1,
        json={"name": "Sample Counter Cam", "rtsp_url": "rtsp://127.0.0.1:8554/sample"},
    ).get_json()
    cam_id = cam["id"]

    # 1. Chatbot rejects biometric / employee-scoring prompts
    bad = client.post(
        "/api/operational/rules/propose",
        headers=h1,
        json={"requirement": "Use face recognition to score employee productivity"},
    )
    assert bad.status_code == 422
    assert bad.get_json()["supported"] is False

    # 2. Chatbot maps valid customer requirement
    prop = client.post(
        "/api/operational/rules/propose",
        headers=h1,
        json={"requirement": "Notify if queue has more than 1 person waiting"},
    )
    assert prop.status_code == 200
    p = prop.get_json()
    assert p["supported"] is True
    assert p["metric"] == "queue_depth"
    assert p["threshold"] == 1

    # 3. Tenant isolation: org 2 cannot trigger sample-run on org 1's camera
    iso = client.post(
        "/api/operational/sample-run",
        headers=h2,
        json={"camera_id": cam_id, "auto_setup_zones": True},
    )
    assert iso.status_code == 404

    # 4. Run sample video once with auto_setup_zones=True to initialize zones + real ONNX/ByteTrack observations
    run1 = client.post(
        "/api/operational/sample-run",
        headers=h1,
        json={"camera_id": cam_id, "auto_setup_zones": True},
    )
    assert run1.status_code == 200, run1.get_json()
    d1 = run1.get_json()
    assert d1["model"] in ("yolox_nano.onnx", "yolox_s.onnx")
    assert d1["frames_processed"] == 25
    assert d1["observations_recorded"] >= 1
    assert d1["latest_observation"] is not None

    # 5. Activate the chatbot-proposed rule on the camera
    rule_res = client.post(
        "/api/operational/rules",
        headers=h1,
        json={
            "camera_id": cam_id,
            "requirement": p["requirement"],
            "metric": p["metric"],
            "threshold": p["threshold"],
            "cooldown_seconds": p["cooldown_seconds"],
        },
    )
    assert rule_res.status_code == 201, rule_res.get_json()

    # 6. Summary endpoint now reports receiving_observations with real zone setup
    summary = client.get(f"/api/operational/summary?camera_id={cam_id}", headers=h1)
    assert summary.status_code == 200
    s_json = summary.get_json()
    assert s_json["status"] == "receiving_observations"
    assert set(["queue", "service", "exit", "counter"]).issubset(set(s_json["zone_types"]))
    assert s_json["observation_samples"] >= 1
