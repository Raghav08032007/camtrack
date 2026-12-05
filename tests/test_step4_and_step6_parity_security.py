"""Step 4 & Step 6: Metadata Search, NVR Ring Buffer Retention/Disk Quota, and Security Tests (Auth Bypass, IDOR, Injection)."""

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from cryptography.fernet import Fernet


def _make_app():
    from backend.app import create_app

    return create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "JWT_SECRET_KEY": "step4-6-test-secret-key-at-least-32-bytes!",
        "FERNET_KEY": Fernet.generate_key().decode(),
        "ENABLE_SCHEDULER": False,
    })


def test_metadata_event_search_and_security_isolation():
    from backend.app.extensions import db
    from backend.app.models import Event

    app = _make_app()
    c = app.test_client()

    # Auth bypass rejected (401)
    assert c.get("/api/events").status_code == 401
    assert c.get("/api/events/search?q=vault").status_code == 401

    # Register two separate organizations
    t1 = c.post("/api/auth/register", json={"organization_name": "Org A", "name": "A", "email": "orga@camtrack.local", "password": "password123"}).get_json()["access_token"]
    t2 = c.post("/api/auth/register", json={"organization_name": "Org B", "name": "B", "email": "orgb@camtrack.local", "password": "password123"}).get_json()["access_token"]
    h1 = {"Authorization": f"Bearer {t1}"}
    h2 = {"Authorization": f"Bearer {t2}"}

    s1 = c.post("/api/sites", json={"name": "Site A"}, headers=h1).get_json()["id"]
    cam1 = c.post("/api/cameras", json={"name": "Vault Cam", "rtsp_url": "rtsp://127.0.0.1:8554/a", "site_id": s1}, headers=h1).get_json()["id"]

    # Cross-tenant IDOR blocked with 404
    assert c.get(f"/api/cameras/{cam1}", headers=h2).status_code == 404
    assert c.delete(f"/api/cameras/{cam1}", headers=h2).status_code == 404

    with app.app_context():
        db.session.add(Event(organization_id=1, camera_id=cam1, type="intrusion", severity="high", meta_json={"zone_name": "Main Vault"}))
        db.session.commit()

    # Metadata search finds Org A's event, never leaks to Org B, and resists SQLi payload
    r_a = c.get("/api/events/search?q=vault", headers=h1)
    assert r_a.status_code == 200
    assert len(r_a.get_json()["events"]) == 1

    r_b = c.get("/api/events/search?q=vault", headers=h2)
    assert r_b.status_code == 200
    assert len(r_b.get_json()["events"]) == 0

    r_sqli = c.get("/api/events/search?q=' OR 1=1 --", headers=h2)
    assert r_sqli.status_code == 200
    assert len(r_sqli.get_json()["events"]) == 0


def test_nvr_continuous_ring_recorder_retention_and_disk_quota():
    from edge_core.nvr_recorder import ContinuousRingRecorder

    with tempfile.TemporaryDirectory(dir=".", ignore_cleanup_errors=True) as td:
        rec = ContinuousRingRecorder(base_dir=Path(td) / "ring", max_disk_mb=0.001, retention_hours=2.0)  # ~1048 bytes cap
        now = datetime.now(timezone.utc)

        # Old segment evicted by retention
        rec.write_segment(1, b"A" * 400, start_ts=now - timedelta(hours=5))
        # Recent segments exceeding disk quota -> oldest evicted
        rec.write_segment(1, b"B" * 600, start_ts=now - timedelta(minutes=10))
        rec.write_segment(1, b"C" * 600, start_ts=now)

        segs = rec.list_segments(camera_id=1)
        assert len(segs) == 1
        assert segs[0]["size_bytes"] == 600
