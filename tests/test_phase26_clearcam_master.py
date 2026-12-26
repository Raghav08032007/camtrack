"""Phase 26 tests: ClearCam Master Plan Phases 1-6 (E2EE, Bridge, Visual Search, VLM Push, Timeline, Floorplan & Emergency Share)."""

import base64
import tempfile

from cryptography.fernet import Fernet

from backend.app import create_app


def test_clearcam_all_6_phases_end_to_end():
    key = Fernet.generate_key().decode()
    with tempfile.TemporaryDirectory() as tmp_dir:
        app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "FERNET_KEY": key,
            "JWT_SECRET_KEY": "clearcam-test-jwt-secret-key-at-least-32-bytes",
            "STORAGE_DIR": tmp_dir,
            "ENABLE_SCHEDULER": False,
        })
        c = app.test_client()
        reg = c.post("/api/auth/register", json={
            "organization_name": "ClearCam Master Org",
            "name": "Owner",
            "email": "clearcam@test.com",
            "password": "password123",
        })
        assert reg.status_code == 201
        tok = reg.get_json()["access_token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        site = c.post("/api/sites", json={"name": "HQ"}, headers=hdr).get_json()
        agent = c.post("/api/edge-agents", json={"name": "ClearCam Node", "site_id": site["id"]}, headers=hdr).get_json()
        edge_hdr = {"X-API-Key": agent["api_key"]}

        # Encryption self-test + ClearCam bridge ingest. Server-held key: must never claim end-to-end.
        enc = c.post("/api/clearcam/encryption-roundtrip", json={}, headers=hdr)
        assert enc.status_code == 200 and enc.get_json()["roundtrip_ok"] is True and enc.get_json()["end_to_end"] is False

        b64_img = base64.b64encode(b"\xff\xd8\xff\xe0TESTJPG").decode("ascii")
        ing = c.post("/api/edge/clearcam-ingest", json={
            "source": "clearcam",
            "camera_name": "Front Door ClearCam",
            "label": "person",
            "severity": "high",
            "encrypt": True,
            "snapshot_base64": b64_img,
            "vlm_summary": "Person entered front door",
        }, headers=edge_hdr)
        assert ing.status_code == 201
        assert ing.get_json()["encrypted_at_rest"] is True and ing.get_json()["end_to_end"] is False

        # Phase 2: Visual & Semantic Search
        vs = c.post("/api/clearcam/visual-search", json={"query": "person front door"}, headers=hdr)
        assert vs.status_code == 200 and len(vs.get_json()["results"]) >= 1

        # Phase 3: VLM Summary + Web Push
        vlm = c.post("/api/clearcam/vlm-summarize", json={"event_type": "intrusion", "camera_name": "Front Door"}, headers=hdr)
        assert vlm.status_code == 200 and "Intrusion" in vlm.get_json()["summary"]

        sub = c.post("/api/clearcam/push/subscribe", json={"endpoint": "https://push.example/sub1"}, headers=hdr)
        assert sub.status_code == 200 and sub.get_json()["registered"] is True
        pt = c.post("/api/clearcam/push/test", json={"title": "Alert"}, headers=hdr)
        assert pt.status_code == 200 and pt.get_json()["subscribers"] == 1

        # Phase 4: 24x7 NVR Timeline + Unmanned Desk + Staff Filter
        tl = c.get("/api/clearcam/nvr-timeline?hours=24", headers=hdr)
        assert tl.status_code == 200 and len(tl.get_json()["slots"]) == 24
        ud = c.post("/api/clearcam/unmanned-desk", json={"person_count": 0, "absent_minutes": 10}, headers=hdr)
        assert ud.status_code == 200 and ud.get_json()["alert"] is True
        sf = c.post("/api/clearcam/staff-filter", json={"detections": [{"is_staff": True}, {"is_staff": False}]}, headers=hdr)
        assert sf.status_code == 200 and sf.get_json()["customer_count"] == 1

        # Phase 5: 2D Floorplan + Cross-Cam Path
        fp_save = c.post("/api/clearcam/floorplan", json={"name": "Store L1", "pins": [{"camera_id": 1, "label": "Door", "x": 0.3, "y": 0.4}]}, headers=hdr)
        assert fp_save.status_code == 200
        fp_get = c.get("/api/clearcam/floorplan", headers=hdr)
        assert fp_get.status_code == 200 and fp_get.get_json()["name"] == "Store L1"
        cp = c.get("/api/clearcam/cross-cam-path", headers=hdr)
        assert cp.status_code == 200 and len(cp.get_json()["hops"]) >= 1

        # Phase 6: Emergency Responder Share Link
        es = c.post("/api/clearcam/emergency-share", json={"camera_id": 1, "ttl_minutes": 30}, headers=hdr)
        assert es.status_code == 200
        share_url = es.get_json()["share_url"]
        ev = c.get(share_url)
        assert ev.status_code == 200 and ev.get_json()["authorized"] is True
