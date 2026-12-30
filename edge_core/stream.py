"""RTSP stream validation, connection testing, and snapshot capture."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass
import ipaddress
import os
from typing import Callable, Optional
import urllib.request
from urllib.parse import urlparse

import cv2
import numpy as np

from edge_core.crypto import mask_rtsp_url
from edge_core.usb_camera import UsbView, parse_usb_url

REASON_FIXES: dict[str, str] = {
    "URL_INVALID": "Check the stream URL format. It must start with rtsp://, rtsps://, http://, or https:// and include a valid host.",
    "AUTH_FAILED": "Camera rejected the username or password. Verify credentials in the camera or NVR settings.",
    "TIMEOUT": "Could not reach the camera within 8 seconds. Check camera power, IP address, port 554, and LAN/firewall.",
    "NO_FRAMES": "Connected to the stream, but no video frames arrived. Check the RTSP channel/sub-stream path.",
    "PATH_NOT_FOUND": "The camera accepted the login but has no stream at this address. Pick the right brand or let CamTrack find the path.",
    "CODEC_UNSUPPORTED": "Stream codec could not be decoded. Switch the camera stream from H.265+/MJPEG to standard H.264.",
}

SHOP_NETWORK_FIX = ("This server is on the internet and cannot reach an address inside a shop. Use Add cameras: the CamTrack box "
                    "or PC at the shop finds the camera and connects it.")


@dataclass
class ConnectionTestResult:
    """Result of testing an RTSP camera stream."""

    success: bool
    reason_code: Optional[str] = None
    fix_message: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    fps: Optional[float] = None

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "reason_code": self.reason_code,
            "fix_message": self.fix_message,
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
        }


def validate_rtsp_url(rtsp_url: str, allow_private_ips: bool = True) -> tuple[bool, Optional[str]]:
    """Validate that a URL is a well-formed rtsp:// or rtsps:// URL.

    When allow_private_ips is False (production cloud mode), blocks loopback,
    private LAN, and link-local/cloud-metadata IPs (e.g. 169.254.169.254) against SSRF.
    """
    if not rtsp_url or not isinstance(rtsp_url, str):
        return False, REASON_FIXES["URL_INVALID"]

    trimmed = rtsp_url.strip()
    try:
        parsed = urlparse(trimmed)
    except Exception:
        return False, REASON_FIXES["URL_INVALID"]

    if parsed.scheme.lower() == "usb":
        # Local USB/webcam device on the edge box; meaningless (and blocked) in cloud mode.
        if not allow_private_ips:
            return False, "USB cameras can only be added through the CamTrack box at the site."
        return (True, None) if parse_usb_url(trimmed) else (False, REASON_FIXES["URL_INVALID"])

    if parsed.scheme.lower() not in {"rtsp", "rtsps", "http", "https"}:
        return False, REASON_FIXES["URL_INVALID"]

    if not parsed.hostname:
        return False, REASON_FIXES["URL_INVALID"]

    if not allow_private_ips:
        host = parsed.hostname.lower()
        if host in {"localhost", "metadata.google.internal"}:
            return False, SHOP_NETWORK_FIX
        try:
            ip_obj = ipaddress.ip_address(host)
            if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
                return False, SHOP_NETWORK_FIX
        except ValueError:
            pass

    return True, None


def _probe_rtsp_status(rtsp_url: str, timeout_seconds: float = 2.5) -> Optional[str]:
    """Authenticated RTSP DESCRIBE to tell a wrong password from a wrong path or a dead host."""
    from edge_core.rtsp_client import classify, rtsp_request

    if urlparse(rtsp_url).scheme.lower() not in ("rtsp", "rtsps"):
        return None
    outcome = classify(rtsp_request(rtsp_url, "DESCRIBE", timeout=timeout_seconds))
    return {
        "AUTH_FAILED": "AUTH_FAILED",
        "AUTH_REQUIRED": "AUTH_FAILED",
        "NOT_FOUND": "PATH_NOT_FOUND",
        "UNREACHABLE": "TIMEOUT",
        "TIMEOUT": "TIMEOUT",
    }.get(outcome)


# The server installs a check here (backend/app/netsafety.py) so an address typed in the app cannot make it reach
# itself or cloud metadata; it returns the URL to open or raises ValueError. The shop PC agent installs none.
_url_guard: Optional[Callable[[str], str]] = None


def set_url_guard(guard: Optional[Callable[[str], str]]) -> None:
    global _url_guard
    _url_guard = guard


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # never follow a camera's redirect
        return None


def _first_mjpeg_frame(resp, limit: int = 5 * 1024 * 1024) -> Optional[np.ndarray]:
    buf = b""
    while len(buf) < limit:
        chunk = resp.read(64 * 1024)
        if not chunk:
            break
        buf += chunk
        start = buf.find(b"\xff\xd8")
        end = buf.find(b"\xff\xd9", start + 2) if start >= 0 else -1
        if end > start >= 0:
            return cv2.imdecode(np.frombuffer(buf[start:end + 2], dtype=np.uint8), cv2.IMREAD_COLOR)
    return None


def _open_and_grab(rtsp_url: str, timeout_seconds: float) -> tuple[Optional[np.ndarray], ConnectionTestResult]:
    """Internal blocking helper to open an RTSP/HTTP stream with OpenCV/FFmpeg and grab one frame."""
    # On Windows, FFmpeg can stall trying IPv6 ::1 for 'localhost' when Docker binds 127.0.0.1
    parsed = urlparse(rtsp_url)
    if parsed.hostname and parsed.hostname.lower() == "localhost":
        rtsp_url = rtsp_url.replace("://localhost", "://127.0.0.1", 1).replace("@localhost", "@127.0.0.1", 1)

    if parsed.scheme == "usb":
        cap = UsbView(rtsp_url)
        try:
            ok, frame = cap.read() if cap.isOpened() else (False, None)
            if not ok or frame is None:
                return None, ConnectionTestResult(success=False, reason_code="NO_FRAMES", fix_message=REASON_FIXES["NO_FRAMES"])
            h, w = frame.shape[:2]
            return frame, ConnectionTestResult(success=True, width=int(w), height=int(h), fps=None)
        finally:
            cap.release()

    if parsed.scheme in ("http", "https"):
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
            with opener.open(rtsp_url, timeout=min(3.0, timeout_seconds)) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                frame = None
                if "image/" in ctype or rtsp_url.lower().endswith((".jpg", ".jpeg", ".png")):
                    raw = resp.read(5 * 1024 * 1024)
                    frame = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
                elif "multipart/x-mixed-replace" in ctype:  # MJPEG: the first whole JPEG in the stream
                    frame = _first_mjpeg_frame(resp)
                if frame is not None and frame.size > 0:
                    h, w = frame.shape[:2]
                    return frame, ConnectionTestResult(success=True, width=int(w), height=int(h), fps=None)
        except Exception:
            pass
        if _url_guard is not None:
            # Phase 12, on the server: FFmpeg's HTTP client follows redirects and playlists to any address, so an
            # http(s) camera is read only by the request above, which never follows a redirect.
            return None, ConnectionTestResult(success=False, reason_code="NO_FRAMES", fix_message=REASON_FIXES["NO_FRAMES"])

    timeout_us = int(max(1.0, timeout_seconds) * 1_000_000)
    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = f"rtsp_transport;tcp|stimeout;{timeout_us}"

    cap = cv2.VideoCapture(rtsp_url, cv2.CAP_FFMPEG)
    try:
        if not cap.isOpened():
            probe_code = _probe_rtsp_status(rtsp_url, timeout_seconds=min(2.5, timeout_seconds))
            code = probe_code or "TIMEOUT"
            return None, ConnectionTestResult(
                success=False,
                reason_code=code,
                fix_message=REASON_FIXES[code],
            )

        ret, frame = cap.read()
        if not ret or frame is None or frame.size == 0:
            fourcc_int = int(cap.get(cv2.CAP_PROP_FOURCC) or 0)
            if fourcc_int == 0:
                code = "NO_FRAMES"
            else:
                code = "CODEC_UNSUPPORTED"
            return None, ConnectionTestResult(
                success=False,
                reason_code=code,
                fix_message=REASON_FIXES[code],
            )

        height, width = frame.shape[:2]
        raw_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        fps = round(raw_fps, 2) if 0.0 < raw_fps <= 120.0 else None

        return frame, ConnectionTestResult(
            success=True,
            width=int(width),
            height=int(height),
            fps=fps,
        )
    finally:
        cap.release()


def grab_snapshot(
    rtsp_url: str,
    timeout_seconds: float = 8.0,
) -> tuple[Optional[np.ndarray], ConnectionTestResult]:
    """Validate URL, open the RTSP stream with a hard timeout, and grab one frame."""
    valid, err = validate_rtsp_url(rtsp_url)
    if not valid:
        return None, ConnectionTestResult(
            success=False,
            reason_code="URL_INVALID",
            fix_message=err or REASON_FIXES["URL_INVALID"],
        )

    open_url = rtsp_url.strip()
    if _url_guard is not None:
        try:
            open_url = _url_guard(open_url)
        except ValueError as exc:
            return None, ConnectionTestResult(success=False, reason_code="URL_BLOCKED", fix_message=str(exc))

    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_open_and_grab, open_url, timeout_seconds)
    try:
        return future.result(timeout=timeout_seconds)
    except FuturesTimeoutError:
        probe_code = _probe_rtsp_status(open_url, timeout_seconds=1.5)
        code = probe_code or "TIMEOUT"
        return None, ConnectionTestResult(
            success=False,
            reason_code=code,
            fix_message=REASON_FIXES[code],
        )
    except Exception:
        _ = mask_rtsp_url(rtsp_url)
        return None, ConnectionTestResult(
            success=False,
            reason_code="TIMEOUT",
            fix_message=REASON_FIXES["TIMEOUT"],
        )
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def test_connection(rtsp_url: str, timeout_seconds: float = 8.0) -> ConnectionTestResult:
    """Test an RTSP connection and return metadata or a plain-language fix."""
    _, result = grab_snapshot(rtsp_url, timeout_seconds=timeout_seconds)
    return result


def encode_jpeg(frame: np.ndarray, quality: int = 85) -> bytes:
    """Encode a BGR OpenCV frame to JPEG bytes."""
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise ValueError("Failed to encode frame as JPEG")
    return buf.tobytes()


RTSP_PRESETS: list[dict[str, str]] = [
    {
        "id": "hikvision",
        "brand": "Hikvision IP / NVR",
        "template": "rtsp://{user}:{password}@{ip}:{port}/Streaming/Channels/{channel}01",
        "sub_template": "rtsp://{user}:{password}@{ip}:{port}/Streaming/Channels/{channel}02",
        "default_port": "554",
        "default_channel": "1",
        "notes": "Main stream: 101, Sub-stream: 102. Enable RTSP in Network → Platform Access.",
    },
    {
        "id": "cpplus_dahua",
        "brand": "CP Plus / Dahua DVR & NVR",
        "template": "rtsp://{user}:{password}@{ip}:{port}/cam/realmonitor?channel={channel}&subtype=0",
        "sub_template": "rtsp://{user}:{password}@{ip}:{port}/cam/realmonitor?channel={channel}&subtype=1",
        "default_port": "554",
        "default_channel": "1",
        "notes": "subtype=0 (HD) or subtype=1 (sub-stream, lower CPU).",
    },
    {
        "id": "tapo",
        "brand": "TP-Link Tapo (C100/C200/C310)",
        "template": "rtsp://{user}:{password}@{ip}:{port}/stream1",
        "sub_template": "rtsp://{user}:{password}@{ip}:{port}/stream2",
        "default_port": "554",
        "default_channel": "1",
        "notes": "Create a Camera Account inside the Tapo App → Advanced Settings.",
    },
    {
        "id": "ezviz",
        "brand": "Ezviz",
        "template": "rtsp://{user}:{password}@{ip}:{port}/h264_stream",
        "default_port": "554",
        "default_channel": "1",
        "notes": "Username is usually 'admin'; password is the 6-letter Verification Code on the sticker.",
    },
    {
        "id": "android_ip_webcam",
        "brand": "Android Phone (IP Webcam App)",
        "template": "rtsp://{ip}:{port}/h264_ulaw.sdp",
        "default_port": "8080",
        "default_channel": "1",
        "notes": "Free test camera using any Android phone on the same Wi-Fi.",
    },
    {
        "id": "mediamtx_demo",
        "brand": "Local MediaMTX Test Stream",
        "template": "rtsp://{ip}:{port}/test",
        "default_port": "8554",
        "default_channel": "1",
        "notes": "Test relay: a recorded clip re-streamed over RTSP by MediaMTX (not a camera).",
    },
]


def build_rtsp_url(
    preset_id: str,
    ip: str,
    user: str = "admin",
    password: str = "",
    port: str = "",
    channel: str = "1",
    stream: str = "main",
) -> str:
    """Build a camera RTSP URL from a known brand preset (credentials percent-encoded)."""
    preset = next((p for p in RTSP_PRESETS if p["id"] == preset_id), None)
    if not preset:
        raise ValueError(f"Unknown RTSP preset: {preset_id}")
    resolved_port = (port or preset["default_port"]).strip()
    resolved_channel = (channel or preset["default_channel"]).strip()
    template = preset.get("sub_template") if stream == "sub" and preset.get("sub_template") else preset["template"]
    from urllib.parse import quote
    return template.format(
        user=quote(user.strip(), safe=""),
        password=quote(password, safe=""),
        ip=ip.strip(),
        port=resolved_port,
        channel=resolved_channel,
    )
