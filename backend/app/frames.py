"""Frame input for on-demand camera checks.

Production code accepts only real pixels: an uploaded image (``image_b64``) or a
live snapshot from the camera. Synthetic frames are produced only by test
fixtures (tests/fixtures/synthetic_frames.py).
"""

import base64

import cv2
import numpy as np
from flask import current_app, jsonify

from edge_core.crypto import decrypt_secret
from edge_core.stream import grab_snapshot


def decode_image_b64(data: str):
    raw = data.split(",")[-1]
    try:
        buf = base64.b64decode(raw)
    except (ValueError, TypeError):
        return None
    arr = np.frombuffer(buf, dtype=np.uint8)
    if arr.size == 0:
        return None
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


def frame_from_request(cam, payload: dict):
    """Return ``(frame, error_response)`` from an uploaded image or a live camera snapshot."""
    if payload.get("image_b64"):
        frame = decode_image_b64(payload["image_b64"])
        if frame is None:
            return None, (jsonify({"error": "Invalid image data"}), 400)
        return frame, None
    rtsp_url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
    frame, res = grab_snapshot(rtsp_url, timeout_seconds=8.0)
    if not res.success or frame is None:
        return None, (jsonify(res.to_dict()), 502)
    return frame, None
