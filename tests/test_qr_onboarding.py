"""Tests for scannable SVG QR generation and camera-frame QR decoding/onboarding."""
import base64
import io

import cv2
import numpy as np
import qrcode

from edge_core.qr_onboarding import decode_qr_from_frame, parse_qr_payload, render_qr_svg


def _qr_b64(text: str) -> str:
    pil_img = qrcode.make(text, box_size=8, border=4).convert("RGB")
    arr = np.array(pil_img)[:, :, ::-1]  # RGB -> BGR
    ok, buf = cv2.imencode(".png", arr)
    assert ok
    return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


def test_qr_svg_generation_and_frame_decode_roundtrip():
    payload = "camtrack://pair?code=ABC234&site=1"
    svg = render_qr_svg(payload)
    assert "<svg" in svg and "<path" in svg

    pil_img = qrcode.make(payload, box_size=8, border=4).convert("RGB")
    bgr = np.array(pil_img)[:, :, ::-1]
    assert decode_qr_from_frame(bgr) == payload
    parsed = parse_qr_payload(payload)
    assert parsed["kind"] == "pairing"
    assert parsed["code"] == "ABC234"
    assert parsed["site_id"] == 1


def test_pairing_code_includes_svg_and_scan_qr_auto_adds_camera(client):
    reg = client.post(
        "/api/auth/register",
        json={"organization_name": "QR Shop", "name": "Owner", "email": "qr-shop@example.com", "password": "password123"},
    ).get_json()
    h = {"Authorization": f"Bearer {reg['access_token']}"}
    site = client.post("/api/sites", headers=h, json={"name": "Branch 1"}).get_json()

    # 1. Pairing endpoint returns scannable SVG QR
    p_res = client.post(f"/api/sites/{site['id']}/pairing-code", headers=h, json={})
    assert p_res.status_code == 201
    p_data = p_res.get_json()
    assert "<svg" in p_data["qr_svg"]

    # 2. Scan a pairing QR image via /api/cameras/scan-qr
    scan_pair = client.post(
        "/api/cameras/scan-qr",
        headers=h,
        json={"image_b64": _qr_b64(p_data["qr_payload"])},
    )
    assert scan_pair.status_code == 200
    sp = scan_pair.get_json()
    assert sp["decoded"] is True
    assert sp["parsed"]["kind"] == "pairing"
    assert sp["parsed"]["code"] == p_data["code"]

    # 3. Scan an RTSP camera QR with auto_add=True -> creates camera automatically
    rtsp_qr = '{"name": "Hikvision Cam 04", "rtsp_url": "rtsp://admin:pass123@192.168.1.64:554/Streaming/Channels/402"}'
    scan_cam = client.post(
        "/api/cameras/scan-qr",
        headers=h,
        json={"image_b64": _qr_b64(rtsp_qr), "site_id": site["id"], "auto_add": True},
    )
    assert scan_cam.status_code == 200
    sc = scan_cam.get_json()
    assert sc["decoded"] is True
    assert sc["parsed"]["kind"] == "camera_json"
    assert sc["camera"]["name"] == "Hikvision Cam 04"
