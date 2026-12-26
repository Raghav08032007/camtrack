"""Tests for production readiness: SSRF protection, DPDP pack, WhatsApp & Razorpay adapters, and OnnxDetector."""

from unittest.mock import MagicMock, patch
import numpy as np

from edge_core.stream import validate_rtsp_url
from tests.test_zone_geometry import det_mod


def test_ssrf_blocks_private_ips_in_cloud_mode():
    assert validate_rtsp_url("rtsp://192.168.1.50/stream1", allow_private_ips=True)[0] is True
    assert validate_rtsp_url("rtsp://192.168.1.50/stream1", allow_private_ips=False)[0] is False
    assert validate_rtsp_url("rtsp://169.254.169.254/latest", allow_private_ips=False)[0] is False
    assert validate_rtsp_url("rtsp://localhost:8554/test", allow_private_ips=False)[0] is False
    assert validate_rtsp_url("rtsps://cam.example.com:554/live", allow_private_ips=False)[0] is True


def test_dpdp_whatsapp_and_razorpay_endpoints(client):
    reg = client.post(
        "/api/auth/register",
        json={"organization_name": "Prod Mart", "name": "Owner", "email": "prod@mart.com", "password": "password123"},
    ).get_json()
    hdr = {"Authorization": f"Bearer {reg['access_token']}"}

    dpdp = client.get("/api/compliance/dpdp-pack", headers=hdr)
    assert dpdp.status_code == 200
    assert "Prod Mart" in dpdp.get_json()["signage_text"]

    wa = client.post("/api/integrations/whatsapp-send", headers=hdr, json={"to": "919999999999", "message": "Test"})
    assert wa.status_code == 403
    assert wa.get_json()["feature_enabled"] is False
    assert wa.get_json()["configured"] is False

    # Phase 12: the one-off order route with prices written in code is gone; plans come from BILLING_PLANS
    assert client.post("/api/billing/create-order", headers=hdr, json={"plan_id": "growth", "cameras": 3}).status_code == 404
    plans = client.get("/api/billing/plans").get_json()
    assert plans["prices_set"] is False and plans["plans"] == [] and "Prices not set yet" in plans["detail"]
    sign = dpdp.get_json()["signage_text"]
    assert "auto-blurred by default" not in sign and "30 days" in sign  # only what CamTrack does


def test_onnx_detector_adapter():
    mock_session = MagicMock()
    mock_session.get_inputs.return_value = [MagicMock(name="images")]
    mock_session.get_inputs.return_value[0].name = "images"
    # [x1, y1, x2, y2, conf, class_id]
    mock_session.run.return_value = [np.array([[[64, 64, 320, 480, 0.88, 0]]])]

    fake_ort = MagicMock()
    fake_ort.InferenceSession.return_value = mock_session

    with patch.dict("sys.modules", {"onnxruntime": fake_ort}):
        det = det_mod.OnnxDetector(model_path="dummy.onnx", input_size=(640, 640), conf_threshold=0.5)
        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        results = det.detect(frame)
        assert len(results) == 1
        assert results[0]["label"] == "person"
        assert results[0]["confidence"] == 0.88
        assert results[0]["bbox"] == [0.1, 0.1, 0.5, 0.75]
