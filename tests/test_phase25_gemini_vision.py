"""Phase 25 tests: Gemini Vision Frame Analyzer & EN/TA/HI Copilot via google-genai SDK."""

import base64
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.fernet import Fernet

from backend.app import create_app
from edge_core.gemini_vision import analyze_cctv_frame_with_gemini, ask_gemini_copilot


def test_gemini_vision_with_fallback_and_offline(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    off = analyze_cctv_frame_with_gemini(b"\xff\xd8\xff\xe0")
    assert off["online"] is False
    assert off["provider"] == "offline_fallback"

    class _FakeClient:
        class interactions:
            @staticmethod
            def create(model, input, store=False):
                return SimpleNamespace(output_text=f"[{model}] 1 person detected near cash counter, no hazards.")

    with patch("edge_core.gemini_vision._get_client", return_value=_FakeClient()):
        res = analyze_cctv_frame_with_gemini(b"\xff\xd8\xff\xe0", vertical="retail")
        assert res["online"] is True
        assert res["provider"] == "gemini"
        assert "cash counter" in res["answer"]

        cop = ask_gemini_copilot("Status?", "Cameras Online: 2/2", language="ta")
        assert cop["online"] is True
        assert cop["language"] == "ta"


def test_gemini_flask_endpoints():
    key = Fernet.generate_key().decode()
    with tempfile.TemporaryDirectory() as tmp_dir:
        app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "FERNET_KEY": key,
            "JWT_SECRET_KEY": "gemini-test-jwt-secret-key-at-least-32-bytes",
            "STORAGE_DIR": tmp_dir,
            "ENABLE_SCHEDULER": False,
        })
        client = app.test_client()
        reg = client.post("/api/auth/register", json={
            "organization_name": "Gemini Org",
            "name": "Owner",
            "email": "gemini@test.com",
            "password": "password123",
        })
        headers = {"Authorization": f"Bearer {reg.get_json()['access_token']}"}
        # Cloud processing must be explicitly enabled by the organization.
        assert client.patch("/api/org/cloud-ai-opt-in", json={"cloud_ai_opt_in": True}, headers=headers).status_code == 200
        b64 = base64.b64encode(b"\xff\xd8\xff\xe0").decode("ascii")

        class _FakeClient:
            class interactions:
                @staticmethod
                def create(model, input, store=False):
                    return SimpleNamespace(output_text="Clear frame; safety compliant.")

        with patch("edge_core.gemini_vision._get_client", return_value=_FakeClient()):
            r1 = client.post("/api/vision/gemini-analyze", json={"image_base64": b64, "vertical": "industrial"}, headers=headers)
            assert r1.status_code == 200
            assert r1.get_json()["online"] is True

            r2 = client.post("/api/vision/gemini-copilot", json={"question": "Summary?", "language": "hi"}, headers=headers)
            assert r2.status_code == 200
            assert r2.get_json()["provider"] == "gemini"
