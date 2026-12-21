"""Phase 1: Translate camera/RTSP connection errors into plain-language fix-it steps."""

from typing import Any


def classify_camera_error(raw_error: str, brightness: float | None = None, blur_score: float | None = None) -> dict[str, Any]:
    """Classify a camera connection or quality failure with actionable owner guidance."""
    text = (raw_error or "").strip().lower()

    if any(k in text for k in ("401", "unauthorized", "auth", "bad password", "wrong password", "login failed", "403")):
        return {
            "error_code": "wrong_password",
            "title": "Camera password rejected",
            "message": "The camera or NVR rejected the username or password.",
            "fix_step": "Check the camera/NVR admin password (note: RTSP passwords are often different from mobile app passwords) and try again.",
        }

    if any(k in text for k in ("timed out", "timeout", "refused", "unreachable", "no route", "host is down", "name or service")):
        return {
            "error_code": "unreachable_device",
            "title": "Camera unreachable on network",
            "message": "Could not reach the camera IP address on RTSP port 554.",
            "fix_step": "Confirm the camera has power, is on the same Wi-Fi/LAN as the edge box, and its IP address hasn't changed after a router restart.",
        }

    if any(k in text for k in ("404", "not found", "stream path", "invalid data", "could not open", "describe")):
        return {
            "error_code": "unknown_stream_path",
            "title": "Stream path not recognized",
            "message": "The camera responded, but this RTSP path did not return video.",
            "fix_step": "Select your camera brand (Hikvision, Dahua, CP Plus, TP-Link, Reolink, Axis) or use 'Try common paths' to detect the working stream.",
        }

    if any(k in text for k in ("agent offline", "no heartbeat", "disconnected")):
        return {
            "error_code": "agent_offline",
            "title": "Edge box is offline",
            "message": "The site edge agent has stopped sending heartbeats.",
            "fix_step": "Check that the shop PC or edge box is powered on, connected to the internet, and that the CamTrack agent is running.",
        }

    if (brightness is not None and brightness < 25) or (blur_score is not None and blur_score < 20):
        return {
            "error_code": "low_quality",
            "title": "Low video quality",
            "message": "The camera connected, but the image is too dark or blurry for reliable detection.",
            "fix_step": "Wipe the lens, check lighting or IR mode, refocus the camera, and confirm no object is blocking the view.",
        }

    return {
        "error_code": "connection_failed",
        "title": "Could not connect to camera",
        "message": raw_error or "Unknown camera connection error.",
        "fix_step": "Verify the RTSP URL, camera power, and local network access, then retry the connection test.",
    }
