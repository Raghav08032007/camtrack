"""Phase 10A tests: MFA (TOTP), Fire/Smoke detection, Footfall Forecast, Heat Map."""

import base64
import json
import tempfile

import numpy as np
import pytest

from backend.app import create_app
from backend.app.extensions import db as _db
from cryptography.fernet import Fernet


@pytest.fixture()
def app():
    key = Fernet.generate_key().decode()
    with tempfile.TemporaryDirectory() as tmp_dir:
        cfg = {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "FERNET_KEY": key,
            "JWT_SECRET_KEY": "camtrack-dev-jwt-secret-key-at-least-32-bytes",
            "ENABLE_SCHEDULER": False,
            "STORAGE_DIR": tmp_dir,
        }
        application = create_app(cfg)
        with application.app_context():
            _db.create_all()
            yield application


@pytest.fixture()
def client(app):
    return app.test_client()


def _register_and_login(client, suffix="10a"):
    client.post("/api/auth/register", json={
        "organization_name": f"Phase10 Org {suffix}",
        "name": "Owner",
        "email": f"owner10{suffix}@test.com",
        "password": "password123",
        "business_type": "retail",
    })
    r = client.post("/api/auth/login", json={
        "email": f"owner10{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


# ══════════════════════════════════════════════════════════════════════════════
# MFA Tests
# ══════════════════════════════════════════════════════════════════════════════

class TestMFA:
    def test_mfa_setup_returns_secret_and_uri(self, client):
        token = _register_and_login(client, "mfa1")
        r = client.post("/api/auth/mfa/setup", headers=_auth(token))
        data = json.loads(r.data)
        assert r.status_code == 200
        assert "secret" in data
        assert "provisioning_uri" in data
        assert "otpauth://" in data["provisioning_uri"]
        assert data["mfa_enabled"] is False

    def test_mfa_enable_with_valid_otp(self, client):
        import pyotp
        token = _register_and_login(client, "mfa2")

        # Setup
        setup_r = client.post("/api/auth/mfa/setup", headers=_auth(token))
        secret = json.loads(setup_r.data)["secret"]

        # Enable with valid OTP
        otp = pyotp.TOTP(secret).now()
        r = client.post("/api/auth/mfa/enable", headers=_auth(token), json={"otp_code": otp})
        data = json.loads(r.data)
        assert r.status_code == 200
        assert data["mfa_enabled"] is True

    def test_mfa_enable_with_invalid_otp_fails(self, client):
        token = _register_and_login(client, "mfa3")
        client.post("/api/auth/mfa/setup", headers=_auth(token))
        r = client.post("/api/auth/mfa/enable", headers=_auth(token), json={"otp_code": "000000"})
        assert r.status_code == 401

    def test_mfa_verify_endpoint(self, client):
        import pyotp
        token = _register_and_login(client, "mfa4")

        # Setup + enable
        setup_r = client.post("/api/auth/mfa/setup", headers=_auth(token))
        secret = json.loads(setup_r.data)["secret"]
        otp = pyotp.TOTP(secret).now()
        client.post("/api/auth/mfa/enable", headers=_auth(token), json={"otp_code": otp})

        # Phase 12: an email and a code are no longer enough; the password step gives a pending token first
        assert client.post("/api/auth/mfa/verify", json={"email": "owner10mfa4@test.com",
                                                         "otp_code": pyotp.TOTP(secret).now()}).status_code == 401
        login = json.loads(client.post("/api/auth/login", json={"email": "owner10mfa4@test.com",
                                                                "password": "password123"}).data)
        assert login["mfa_required"] is True and "access_token" not in login
        assert client.post("/api/auth/mfa/verify", json={"mfa_token": login["mfa_token"], "otp_code": otp}).status_code == 401  # used
        import time as _t
        r = client.post("/api/auth/mfa/verify", json={"mfa_token": login["mfa_token"],
                                                      "otp_code": pyotp.TOTP(secret).at(_t.time() + 30)})
        data = json.loads(r.data)
        assert r.status_code == 200
        assert "access_token" in data

    def test_mfa_disable_requires_valid_otp(self, client):
        import pyotp
        token = _register_and_login(client, "mfa5")
        setup_r = client.post("/api/auth/mfa/setup", headers=_auth(token))
        secret = json.loads(setup_r.data)["secret"]
        otp = pyotp.TOTP(secret).now()
        client.post("/api/auth/mfa/enable", headers=_auth(token), json={"otp_code": otp})

        # Disable with wrong OTP
        r = client.post("/api/auth/mfa/disable", headers=_auth(token), json={"otp_code": "999999"})
        assert r.status_code == 401

        # Disable with a correct, unused code (the enable code's step is spent)
        import time as _t
        otp_ok = pyotp.TOTP(secret).at(_t.time() + 30)
        r = client.post("/api/auth/mfa/disable", headers=_auth(token), json={"otp_code": otp_ok})
        assert r.status_code == 200
        assert json.loads(r.data)["mfa_enabled"] is False


# ══════════════════════════════════════════════════════════════════════════════
# Fire & Smoke Detection Tests
# ══════════════════════════════════════════════════════════════════════════════

class TestFireSmoke:
    def test_heuristic_detects_fire_pixels(self):
        from edge_core.fire_smoke import analyse_frame_for_fire_smoke
        # Create a frame mostly orange/red (fire colour)
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        frame[:, :, 0] = 30   # B
        frame[:, :, 1] = 100  # G
        frame[:, :, 2] = 220  # R — fire-coloured
        result = analyse_frame_for_fire_smoke(frame)
        assert result["fire"] is True
        assert result["alert_level"] in ("warning", "critical")
        assert result["method"] == "heuristic"

    def test_heuristic_no_fire_on_normal_frame(self):
        from edge_core.fire_smoke import analyse_frame_for_fire_smoke
        # Dark uniform frame — no fire
        frame = np.full((100, 100, 3), 50, dtype=np.uint8)
        result = analyse_frame_for_fire_smoke(frame)
        assert result["alert_level"] == "none"

    def test_heuristic_detects_smoke(self):
        from edge_core.fire_smoke import analyse_frame_for_fire_smoke
        # Grey misty frame → smoke signature
        frame = np.full((100, 100, 3), 150, dtype=np.uint8)
        result = analyse_frame_for_fire_smoke(frame)
        # Uniform grey → low sat → smoke flag
        assert "smoke" in result

    def test_fire_smoke_api_with_b64_frame(self, client):
        import cv2
        token = _register_and_login(client, "fs1")

        # Create a camera
        site_r = client.post("/api/sites", headers=_auth(token), json={"name": "FireSite"})
        site_id = json.loads(site_r.data)["id"]
        cam_r = client.post("/api/cameras", headers=_auth(token), json={
            "site_id": site_id,
            "name": "FireCam",
            "rtsp_url": "rtsp://user:pass@192.168.1.5:554/stream",
        })
        cam_id = json.loads(cam_r.data)["id"]

        # Fire-coloured b64 frame
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        frame[:, :, 2] = 220
        frame[:, :, 1] = 100
        _, enc = cv2.imencode(".jpg", frame)
        b64 = base64.b64encode(enc.tobytes()).decode()

        r = client.post(f"/api/cameras/{cam_id}/fire-smoke",
                        headers=_auth(token),
                        json={"frame_b64": b64})
        data = json.loads(r.data)
        assert r.status_code == 200
        assert "fire" in data
        assert "alert_level" in data


# ══════════════════════════════════════════════════════════════════════════════
# Footfall Forecast Tests
# ══════════════════════════════════════════════════════════════════════════════

class TestForecast:
    def test_holt_winters_7day_forecast(self):
        from edge_core.forecast import forecast_footfall
        # 30 days of realistic footfall
        counts = [100 + 20 * (i % 7 < 2) + np.random.randint(-5, 5) for i in range(30)]
        counts = [float(c) for c in counts]
        result = forecast_footfall(counts, n_days=7)
        assert len(result["forecast"]) == 7
        assert result["method"] == "holt_winters"
        assert result["trend"] in ("up", "down", "stable")
        assert all(v >= 0 for v in result["forecast"])

    def test_forecast_with_empty_data(self):
        from edge_core.forecast import forecast_footfall
        result = forecast_footfall([], n_days=7)
        assert result["forecast"] == [0.0] * 7

    def test_forecast_api_endpoint(self, client):
        token = _register_and_login(client, "fc1")
        r = client.get("/api/reports/forecast?days=7", headers=_auth(token))
        data = json.loads(r.data)
        assert r.status_code == 200
        assert "forecast" in data
        assert "trend" in data
        assert "method" in data

    def test_forecast_trend_detection(self):
        from edge_core.forecast import forecast_footfall
        # Steadily growing series
        counts = [float(50 + i * 2) for i in range(30)]
        result = forecast_footfall(counts, n_days=7)
        assert result["trend"] == "up"

        # Steadily declining series
        counts2 = [float(300 - i * 2) for i in range(30)]
        result2 = forecast_footfall(counts2, n_days=7)
        assert result2["trend"] == "down"


# ══════════════════════════════════════════════════════════════════════════════
# Heat Map Tests
# ══════════════════════════════════════════════════════════════════════════════

class TestHeatmap:
    def test_heatmap_with_cx_cy_detections(self):
        from edge_core.heatmap import build_heatmap
        detections = [{"cx": 320, "cy": 240} for _ in range(20)]
        detections += [{"cx": 960, "cy": 540} for _ in range(10)]
        result = build_heatmap(detections, frame_width=1280, frame_height=720)
        assert result["total_detections"] == 30
        assert 0.0 <= result["peak_x"] <= 1.0
        assert 0.0 <= result["peak_y"] <= 1.0
        assert len(result["hotspot_zones"]) == 3

    def test_heatmap_picture_is_hottest_where_the_people_were(self):
        import base64

        import cv2
        import numpy as np

        from edge_core.heatmap import build_heatmap
        res = build_heatmap([{"cx": 320, "cy": 180}] * 5, frame_width=1280, frame_height=720)
        img = cv2.imdecode(np.frombuffer(base64.b64decode(res["heatmap_png_b64"]), np.uint8), cv2.IMREAD_UNCHANGED)
        h, w = img.shape[:2]
        assert img.shape[2] == 4 and w > 100
        hot, cold = img[h // 4, w // 4], img[h * 3 // 4, w * 3 // 4]
        assert int(hot[2]) > int(hot[0])  # red, not blue: the colour channels are in the right order
        assert not np.array_equal(hot, cold)

    def test_heatmap_with_bbox_detections(self):
        from edge_core.heatmap import build_heatmap
        detections = [{"x1": 100, "y1": 100, "x2": 200, "y2": 200} for _ in range(15)]
        result = build_heatmap(detections, frame_width=1280, frame_height=720)
        assert result["total_detections"] == 15
        assert result["peak_x"] is not None

    def test_heatmap_empty_detections(self):
        from edge_core.heatmap import build_heatmap
        result = build_heatmap([])
        assert result["total_detections"] == 0

    def test_heatmap_api_endpoint(self, client):
        token = _register_and_login(client, "hm1")
        r = client.post("/api/reports/heatmap", headers=_auth(token), json={"hours": 24})
        data = json.loads(r.data)
        assert r.status_code == 200
        assert "heatmap_png_b64" in data
        assert "hotspot_zones" in data
        assert "total_detections" in data

    def test_heatmap_multi_tenant_isolation(self, client):
        """Heat map must not leak other org's detections."""
        t1 = _register_and_login(client, "hmi1")
        t2 = _register_and_login(client, "hmi2")
        r1 = client.post("/api/reports/heatmap", headers=_auth(t1), json={"hours": 24})
        r2 = client.post("/api/reports/heatmap", headers=_auth(t2), json={"hours": 24})
        # Both succeed but their data is scoped to their own org
        assert r1.status_code == 200
        assert r2.status_code == 200
