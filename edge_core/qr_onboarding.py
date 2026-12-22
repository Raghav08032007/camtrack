"""QR Code generation (SVG) and camera-frame QR decoding for onboarding & camera setup."""
from __future__ import annotations

import io
import json
from typing import Any
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np
import qrcode
import qrcode.image.svg


def render_qr_svg(payload: str) -> str:
    """Render a scannable SVG QR code string without external CDN dependencies."""
    img = qrcode.make(payload, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode("utf-8")


def decode_qr_from_frame(frame: np.ndarray) -> str | None:
    """Detect and decode a QR code from a BGR image/video frame using OpenCV."""
    if frame is None or frame.size == 0:
        return None
    detector = cv2.QRCodeDetector()
    text, _pts, _ = detector.detectAndDecode(frame)
    if text and text.strip():
        return text.strip()
    # Retry on grayscale with contrast normalization for dark/IR camera feeds
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    norm = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX)
    text, _pts, _ = detector.detectAndDecode(norm)
    return text.strip() if text and text.strip() else None


def parse_qr_payload(raw_text: str) -> dict[str, Any]:
    """Parse pairing, RTSP, camera JSON, or Hikvision/EZVIZ device serial QR payloads."""
    text = (raw_text or "").strip()
    lower = text.lower()

    if lower.startswith("camtrack://pair"):
        parsed = urlparse(text)
        qs = parse_qs(parsed.query)
        code = (qs.get("code") or [""])[0].strip().upper()
        site_raw = (qs.get("site") or [None])[0]
        return {
            "kind": "pairing",
            "code": code,
            "site_id": int(site_raw) if site_raw and str(site_raw).isdigit() else None,
            "raw": text,
        }

    if lower.startswith(("rtsp://", "rtsps://")):
        return {"kind": "rtsp", "rtsp_url": text, "name": "QR Camera", "raw": text}

    if text.startswith("{") and text.endswith("}"):
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                if data.get("rtsp_url"):
                    return {
                        "kind": "camera_json",
                        "name": str(data.get("name") or "QR Camera").strip()[:120],
                        "rtsp_url": str(data["rtsp_url"]).strip(),
                        "raw": text,
                    }
                if data.get("serial") or data.get("sn"):
                    return {
                        "kind": "device_serial",
                        "serial": str(data.get("serial") or data.get("sn")).strip(),
                        "verify_code": str(data.get("verify_code") or "").strip(),
                        "note": "Device serial QR detected. Enter local camera/NVR IP and password to build the RTSP URL.",
                        "raw": text,
                    }
        except json.JSONDecodeError:
            pass

    return {"kind": "text", "raw": text}
