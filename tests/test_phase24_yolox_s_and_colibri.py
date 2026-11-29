"""Phase 24 tests: YOLOX-S ONNX (640x640) upgrade & Colibri local VLM/Copilot integration."""

import base64
import json
import os
import sys
import tempfile
from unittest.mock import patch

import numpy as np
from cryptography.fernet import Fernet

from backend.app import create_app
from edge_core.colibri_client import ask_colibri_copilot, verify_snapshot_with_colibri

_EDGE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "edge-agent")
if _EDGE_DIR not in sys.path:
    sys.path.insert(0, _EDGE_DIR)

from detector import OnnxDetector  # noqa: E402


def test_yolox_s_onnx_inference_and_autodetect_640():
    model_path = os.path.join(_EDGE_DIR, "models", "yolox_s.onnx")
    assert os.path.exists(model_path), "yolox_s.onnx must be downloaded"
    det = OnnxDetector(model_path=model_path, conf_threshold=0.3)
    assert det.input_size == (640, 640)
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    results = det.detect(frame)
    assert isinstance(results, list)


def test_colibri_client_online_mock_and_offline_fallback():
    fake_jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF"
    with patch("edge_core.colibri_client._post_chat_completions", return_value={
        "choices": [{"message": {"content": "Worker is wearing a yellow hardhat near bay 2."}}]
    }):
        res = verify_snapshot_with_colibri(fake_jpg, question="Is worker wearing hardhat?")
        assert res["online"] is True
        assert res["provider"] == "colibri"
        assert "hardhat" in res["answer"].lower()

        cop = ask_colibri_copilot("Any alerts?", "1 alert today", language="ta")
        assert cop["online"] is True
        assert cop["language"] == "ta"

    # Offline fallback (unreachable port)
    off = verify_snapshot_with_colibri(fake_jpg, base_url="http://127.0.0.1:59999/v1", timeout=0.3)
    assert off["online"] is False
    assert off["provider"] == "offline_fallback"


def test_colibri_flask_endpoints():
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
        client = app.test_client()
        reg = client.post("/api/auth/register", json={
            "organization_name": "Colibri Test Org",
            "name": "Tester",
            "email": "colibri@test.com",
            "password": "password123",
        })
        headers = {"Authorization": f"Bearer {reg.get_json()['access_token']}"}
        b64 = base64.b64encode(b"\xff\xd8\xff\xe0").decode("ascii")

        with patch("edge_core.colibri_client._post_chat_completions", return_value={
            "choices": [{"message": {"content": "Verified clear."}}]
        }):
            r1 = client.post("/api/vision/colibri-verify", json={"image_base64": b64}, headers=headers)
            assert r1.status_code == 200
            assert r1.get_json()["online"] is True

            r2 = client.post("/api/vision/colibri-copilot", json={"question": "Status?", "language": "hi"}, headers=headers)
            assert r2.status_code == 200
            assert r2.get_json()["provider"] == "colibri"
