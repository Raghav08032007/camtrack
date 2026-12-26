"""Step 5 & E2E Flow Tests: Owner 3-Question Dashboard, Feedback Thresholds, Signage, NVR Segments & Full API E2E."""

from cryptography.fernet import Fernet


def _make_app():
    from backend.app import create_app

    return create_app({
        "TESTING": True,
        "ALLOW_LOOPBACK_CAMERAS": True,  # placeholder camera addresses on 127.0.0.1
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "JWT_SECRET_KEY": "step5-e2e-test-secret-key-at-least-32-bytes!",
        "FERNET_KEY": Fernet.generate_key().decode(),
        "ENABLE_SCHEDULER": False,
    })


def test_full_owner_e2e_flow_and_feedback_thresholds():
    app = _make_app()
    c = app.test_client()

    # 1. Register -> site -> camera -> zone
    reg = c.post("/api/auth/register", json={
        "organization_name": "Kaveri Mart",
        "name": "Owner",
        "email": "kaveri@camtrack.local",
        "password": "password123",
    })
    assert reg.status_code == 201
    hdr = {"Authorization": f"Bearer {reg.get_json()['access_token']}"}

    site_id = c.post("/api/sites", json={"name": "Main Branch"}, headers=hdr).get_json()["id"]
    cam_id = c.post("/api/cameras", json={"name": "Counter Cam", "rtsp_url": "rtsp://127.0.0.1:8554/s1", "site_id": site_id}, headers=hdr).get_json()["id"]
    z = c.post(f"/api/cameras/{cam_id}/zones", json={
        "name": "Cash Counter",
        "type": "intrusion",
        "polygon_json": [{"x": 0.1, "y": 0.1}, {"x": 0.9, "y": 0.1}, {"x": 0.9, "y": 0.9}, {"x": 0.1, "y": 0.9}],
    }, headers=hdr)
    assert z.status_code == 201

    # 2. Seed 3 events via DB (representing edge uploads) & verify dashboard 3-question counts
    from backend.app.extensions import db
    from backend.app.models import Event

    event_ids = []
    with app.app_context():
        for i in range(3):
            ev = Event(organization_id=1, camera_id=cam_id, type="intrusion", severity="high", meta_json={"confidence": 0.82, "zone_name": "Cash Counter"})
            db.session.add(ev)
            db.session.flush()
            event_ids.append(ev.id)
        db.session.commit()

    dash = c.get("/api/dashboard", headers=hdr).get_json()
    assert dash["events_today"] == 3
    assert dash["high_severity_today"] == 3
    assert dash["cameras_total"] == 1

    # 3. Thumbs down feedback -> raises recommended confidence threshold
    for eid in event_ids:
        fb = c.patch(f"/api/events/{eid}/feedback", json={"feedback": "down"}, headers=hdr)
        assert fb.status_code == 200
    fb_last = c.patch(f"/api/events/{event_ids[-1]}/feedback", json={"feedback": "down"}, headers=hdr).get_json()
    assert fb_last["recommended_confidence_threshold"] > 0.45

    # 4. Signage template (EN/TA/HI) & NVR segments & search & owner report
    sig = c.get("/api/org/signage-template", headers=hdr)
    assert sig.status_code == 200
    assert {"en", "ta", "hi"} <= set(sig.get_json()["templates"].keys())

    # The server-side "NVR segments" list was removed in Phase 3 (nothing wrote to it, and it was not per shop);
    # recordings live on the shop PC and reach the timeline through the agent's report.
    assert c.get("/api/clearcam/nvr-segments", headers=hdr).status_code == 404

    srch = c.get("/api/events/search?q=counter", headers=hdr)
    assert srch.status_code == 200
    assert len(srch.get_json()["events"]) == 3
