"""Unit tests for edge_core health scoring, URL validation, crypto, and isolation."""

import ast
from pathlib import Path

from cryptography.fernet import Fernet
import cv2
import numpy as np

from edge_core.config import HealthThresholds
from edge_core.crypto import decrypt_secret, encrypt_secret, mask_rtsp_url
from edge_core.health import evaluate_frame_health
from edge_core.stream import validate_rtsp_url


def _make_sharp_image(width: int = 320, height: int = 240, seed_offset: int = 0) -> np.ndarray:
    """Create a bright, high-contrast checkerboard/textured image."""
    img = np.zeros((height, width, 3), dtype=np.uint8)
    block = 20
    for y in range(0, height, block):
        for x in range(0, width, block):
            if ((x // block) + (y // block) + seed_offset) % 2 == 0:
                img[y : y + block, x : x + block] = (200, 210, 220)
            else:
                img[y : y + block, x : x + block] = (60, 70, 80)
    return img


def test_normal_image_is_ok():
    frame = _make_sharp_image()
    res = evaluate_frame_health(frame, reachable=True)
    assert res.health_status == "OK"
    assert res.health_score == 100
    assert res.is_frozen is False


def test_dark_image_is_degraded():
    dark = np.full((240, 320, 3), 8, dtype=np.uint8)
    # Add tiny texture so only darkness triggers or verify score drops
    res = evaluate_frame_health(dark, reachable=True)
    assert res.health_status == "DEGRADED"
    assert res.health_score < 100
    assert any("dark" in r.lower() for r in res.health_reasons)


def test_blurred_image_is_degraded():
    sharp = _make_sharp_image()
    blurred = cv2.GaussianBlur(sharp, (51, 51), 15)
    res = evaluate_frame_health(blurred, reachable=True)
    assert res.health_status == "DEGRADED"
    assert res.health_score < 100
    assert any("blurred" in r.lower() for r in res.health_reasons)


def test_frozen_across_three_checks():
    frame = _make_sharp_image()
    thresholds = HealthThresholds(frozen_consecutive_checks=3)

    r1 = evaluate_frame_health(frame, reachable=True, thresholds=thresholds)
    assert r1.health_status == "OK"
    assert r1.consecutive_frozen == 1

    r2 = evaluate_frame_health(
        frame,
        reachable=True,
        previous_signature=r1.frame_signature,
        previous_frozen_count=r1.consecutive_frozen,
        thresholds=thresholds,
    )
    assert r2.health_status == "OK"
    assert r2.consecutive_frozen == 2

    r3 = evaluate_frame_health(
        frame,
        reachable=True,
        previous_signature=r2.frame_signature,
        previous_frozen_count=r2.consecutive_frozen,
        thresholds=thresholds,
    )
    assert r3.health_status == "DEGRADED"
    assert r3.is_frozen is True
    assert any("frozen" in r.lower() for r in r3.health_reasons)


def test_offline_camera():
    res = evaluate_frame_health(None, reachable=False)
    assert res.health_status == "OFFLINE"
    assert res.health_score == 0


def test_url_validation_and_masking():
    assert validate_rtsp_url("rtsp://admin:secret@192.168.1.10:554/stream1")[0] is True
    assert validate_rtsp_url("rtsps://localhost:8554/test")[0] is True
    assert validate_rtsp_url("http://192.168.1.10/video")[0] is True
    assert validate_rtsp_url("ftp://192.168.1.10/video")[0] is False

    masked = mask_rtsp_url("rtsp://admin:supersecret@192.168.1.10:554/stream1")
    assert "supersecret" not in masked
    assert "admin:****@192.168.1.10:554/stream1" in masked


def test_fernet_roundtrip():
    key = Fernet.generate_key().decode("utf-8")
    raw = "rtsp://admin:MyPass123@10.0.0.5:554/h264"
    enc = encrypt_secret(raw, key)
    assert "MyPass123" not in enc
    assert decrypt_secret(enc, key) == raw


def test_edge_core_has_no_flask_imports():
    edge_dir = Path("edge_core")
    for py_file in edge_dir.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("flask"), f"Flask import in {py_file}"
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    assert not node.module.startswith("flask"), f"Flask import in {py_file}"
