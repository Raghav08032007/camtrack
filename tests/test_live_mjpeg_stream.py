"""Tests for direct live MJPEG camera streaming without MediaMTX/Docker."""

import tempfile
from unittest.mock import patch

import numpy as np
import pytest
from cryptography.fernet import Fernet

from backend.app import create_app


@pytest.fixture()
def client():
    key = Fernet.generate_key().decode()
    with tempfile.TemporaryDirectory() as tmp_dir:
        app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "FERNET_KEY": key,
            "JWT_SECRET_KEY": "test-jwt-secret-key-at-least-32-bytes",
            "STORAGE_DIR": tmp_dir,
            "ENABLE_SCHEDULER": False,
        })
        with app.test_client() as c:
            yield c


def _register_and_create_cam(client, email: str, org_name: str):
    reg = client.post(
        "/api/auth/register",
        json={
            "organization_name": org_name,
            "name": "Owner",
            "email": email,
            "password": "password123",
            "business_type": "retail",
        },
    )
    assert reg.status_code == 201
    token = reg.get_json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    site = client.post("/api/sites", json={"name": "Main Site"}, headers=headers).get_json()
    cam = client.post(
        "/api/cameras",
        json={"name": "Front Cam", "rtsp_url": "rtsp://192.168.1.50:554/stream1", "site_id": site["id"]},
        headers=headers,
    ).get_json()
    return token, headers, cam["id"]


def test_mjpeg_stream_auth_isolation_and_frames(client):
    token1, headers1, cam_id = _register_and_create_cam(client, "mjpeg1@test.com", "Org One")
    token2, _, _ = _register_and_create_cam(client, "mjpeg2@test.com", "Org Two")

    # 1. Stream URL metadata includes mjpeg_url
    info = client.get(f"/api/cameras/{cam_id}/stream-url", headers=headers1)
    assert info.status_code == 200
    assert info.get_json()["mjpeg_url"] == f"/api/cameras/{cam_id}/mjpeg"

    # 2. Invalid query token rejected
    bad = client.get(f"/api/cameras/{cam_id}/mjpeg?token=bad.jwt.token")
    assert bad.status_code == 401

    # 3. Cross-tenant isolation enforced
    cross = client.get(f"/api/cameras/{cam_id}/mjpeg?token={token2}")
    assert cross.status_code == 404

    # 4. Valid token streams multipart/x-mixed-replace JPEG frames
    class _FakeCap:
        def __init__(self, _url):
            self.calls = 0

        def isOpened(self):
            return True

        def read(self):
            self.calls += 1
            if self.calls == 1:
                return True, np.zeros((64, 64, 3), dtype=np.uint8)
            return False, None

        def release(self):
            pass

    with patch("backend.app.routes.cv2.VideoCapture", _FakeCap):
        res = client.get(f"/api/cameras/{cam_id}/mjpeg?token={token1}")
        assert res.status_code == 200
        assert "multipart/x-mixed-replace" in res.content_type
        assert b"Content-Type: image/jpeg" in res.data
