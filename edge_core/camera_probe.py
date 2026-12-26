"""Find a working stream for one camera using ONE owner-supplied username/password.

Order: ONVIF GetStreamUri (asks the camera) -> brand library -> generic paths.
Stops at the first wrong-password answer so NVRs do not lock the account.
Never tries default or guessed passwords: only the credentials passed in.
"""

from __future__ import annotations

import base64
import time
from typing import Any, Optional
from urllib.parse import urlparse

import cv2

from edge_core.crypto import mask_rtsp_url
from edge_core.health import compute_blur_variance, compute_brightness
from edge_core.onvif_client import OnvifError, resolve_stream
from edge_core.placement import analyze_camera_placement
from edge_core.rtsp_client import classify, rtsp_request
from edge_core.rtsp_library import build_url, candidate_paths

# Plain-language fixes; the UI translates by code (EN/TA/HI).
FIXES: dict[str, str] = {
    "WRONG_PASSWORD": "The camera rejected the username or password. Use the login you set on the camera or NVR "
                      "(for Tapo: the Camera Account from the Tapo app). We stopped after one try so the camera does not lock you out.",
    "PASSWORD_REQUIRED": "This camera needs a username and password. Enter the camera or NVR login.",
    "NO_REPLY_AFTER_LOGIN": "The camera asked for a password, then did not reply after we sent it. Usually the password "
                            "is wrong (some cameras pause after a failed login) or the camera is busy. Check the password "
                            "and try again in a minute. We stopped after one try so the camera does not lock you out.",
    "UNREACHABLE": "The camera did not answer. Check it is powered, on the same network as the CamTrack box, and that RTSP is enabled.",
    "UNKNOWN_STREAM_PATH": "The camera answered but none of the known stream paths worked. Enable ONVIF on the camera, "
                           "or copy the RTSP address from the camera's manual into 'Advanced: stream address'.",
    "NO_VIDEO": "The stream opened but no video arrived. Switch the camera stream to H.264, or try the sub-stream.",
    "LOW_QUALITY": "Video works but the picture is poor (too dark or blurred). Clean the lens, add light, or refocus.",
    "AGENT_OFFLINE": "The CamTrack box at this site is offline. Check it is switched on and connected to the internet.",
}

MAX_PATH_ATTEMPTS = 12


def _thumbnail_b64(frame: Any, width: int = 320) -> str:
    h, w = frame.shape[:2]
    small = cv2.resize(frame, (width, max(1, int(h * width / max(1, w)))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", small, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
    return base64.b64encode(buf.tobytes()).decode("ascii") if ok else ""


def grab_frame(url: str, timeout: float = 8.0, frames: int = 30) -> tuple[Optional[Any], dict[str, Any]]:
    """Open a stream (RTSP/HTTP/usb://N), read several frames, measure FPS."""
    import os
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as FTimeout

    def _work() -> tuple[Optional[Any], dict[str, Any]]:
        if url.startswith("usb://"):
            cap = cv2.VideoCapture(int(url[6:] or 0))
        else:
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp|stimeout;5000000"
            cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        try:
            if not cap.isOpened():
                return None, {"opened": False}
            last = None
            got = 0
            timed = 0
            t_half = None
            for i in range(frames):
                ok, fr = cap.read()
                if ok and fr is not None:
                    last, got = fr, got + 1
                    # first half drains frames the server buffered; time only the second half
                    if i == frames // 2:
                        t_half = time.monotonic()
                    elif t_half is not None:
                        timed += 1
            dt = (time.monotonic() - t_half) if t_half else 0.0
            reported = cap.get(cv2.CAP_PROP_FPS) or 0.0
            return last, {"opened": True, "frames_read": got, "measured_fps": round(timed / dt, 1) if dt > 0 and timed > 1 else None,
                          "reported_fps": round(float(reported), 1) if 0 < reported < 240 else None}
        finally:
            cap.release()

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        return pool.submit(_work).result(timeout=timeout)
    except FTimeout:
        return None, {"opened": False, "timeout": True}
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def verify_frame(url: str, timeout: float = 8.0) -> dict[str, Any]:
    """Grab a test frame and report resolution, FPS, brightness, sharpness, placement score."""
    frame, meta = grab_frame(url, timeout=timeout)
    if frame is None:
        return {"ok": False, "reason_code": "NO_VIDEO", "fix": FIXES["NO_VIDEO"], **meta}
    h, w = frame.shape[:2]
    placement = analyze_camera_placement(frame)
    brightness = round(compute_brightness(frame), 1)
    sharpness = round(compute_blur_variance(frame), 1)
    low = placement["placement_score"] < 60
    return {
        "ok": True,
        "resolution": f"{w}x{h}",
        "fps": meta.get("reported_fps") or meta.get("measured_fps"),
        "measured_fps": meta.get("measured_fps"),
        "brightness": brightness,
        "sharpness": sharpness,
        "placement": placement,
        "quality_warning": {"reason_code": "LOW_QUALITY", "fix": FIXES["LOW_QUALITY"]} if low else None,
        "thumbnail_b64": _thumbnail_b64(frame),
    }


def probe_camera(
    ip: str,
    username: str = "",
    password: str = "",
    brand: Optional[str] = None,
    onvif_xaddrs: Optional[list[str]] = None,
    rtsp_port: Optional[int] = None,
    channel: int = 1,
    stream: str = "main",
    custom_path: Optional[str] = None,
    verify: bool = True,
) -> dict[str, Any]:
    """Return {ok, reason_code, fix, rtsp_url (secret), rtsp_url_masked, path, source, attempts, verification}."""
    attempts: list[dict[str, Any]] = []
    onvif_device: dict[str, str] = {}
    candidates: list[dict[str, Any]] = []

    # 1. Ask the camera (ONVIF). A wrong password here ends the probe.
    for xaddr in (onvif_xaddrs or [])[:1]:
        try:
            res = resolve_stream(xaddr, username, password, stream=stream)
            onvif_device = res["device"]
            u = urlparse(res["rtsp_uri"])
            path = u.path + (("?" + u.query) if u.query else "")
            candidates.append({"brand": "onvif", "path": path, "port": u.port or 554, "verified": "onvif", "source": "GetStreamUri"})
            attempts.append({"method": "onvif", "result": "OK"})
        except OnvifError as exc:
            attempts.append({"method": "onvif", "result": exc.code})
            if exc.code == "AUTH_FAILED":
                return _fail("WRONG_PASSWORD", attempts, onvif_device)

    brand_hint = brand or (onvif_device.get("Manufacturer") or None)
    if custom_path:
        candidates.insert(0, {"brand": "custom", "path": custom_path, "verified": "owner", "source": "owner-entered"})
    candidates += candidate_paths(brand_hint, channel=channel, stream=stream, max_paths=MAX_PATH_ATTEMPTS)

    port_default = int(rtsp_port or 554)
    dead_ports: set[int] = set()
    live_ports: set[int] = set()
    tried: set[tuple[int, str]] = set()
    for cand in candidates[:MAX_PATH_ATTEMPTS + 2]:
        port = int(cand.get("port") or port_default)
        if (port, cand["path"]) in tried or port in dead_ports:
            continue
        tried.add((port, cand["path"]))
        url = build_url(ip, cand["path"], username, password, port)
        outcome = classify(rtsp_request(url, "DESCRIBE", timeout=3.0))
        attempts.append({"method": "rtsp", "path": cand["path"], "port": port, "result": outcome})
        if outcome == "OK":
            result: dict[str, Any] = {
                "ok": True, "reason_code": None, "fix": None, "rtsp_url": url, "rtsp_url_masked": mask_rtsp_url(url),
                "path": cand["path"], "port": port, "path_source": cand["brand"], "path_verified": cand["verified"],
                "brand": brand_hint, "onvif_device": onvif_device, "attempts": attempts,
            }
            if verify:
                v = verify_frame(url)
                result["verification"] = v
                if not v["ok"]:
                    result.update(ok=False, reason_code="NO_VIDEO", fix=FIXES["NO_VIDEO"])
            return result
        if outcome == "AUTH_FAILED":
            return _fail("WRONG_PASSWORD", attempts, onvif_device)
        if outcome == "AUTH_NO_REPLY":  # the password was sent: never send it again (lockout rule)
            return _fail("NO_REPLY_AFTER_LOGIN", attempts, onvif_device)
        if outcome == "AUTH_REQUIRED":
            return _fail("PASSWORD_REQUIRED", attempts, onvif_device)
        if outcome in ("UNREACHABLE", "TIMEOUT") and port not in live_ports:
            dead_ports.add(port)  # same host:port will fail for every path
            continue
        live_ports.add(port)
    if not live_ports:
        return _fail("UNREACHABLE", attempts, onvif_device)
    return _fail("UNKNOWN_STREAM_PATH", attempts, onvif_device)


def _fail(code: str, attempts: list[dict[str, Any]], device: dict[str, str]) -> dict[str, Any]:
    return {"ok": False, "reason_code": code, "fix": FIXES[code], "attempts": attempts, "onvif_device": device}


def probe_usb(index: int) -> dict[str, Any]:
    url = f"usb://{int(index)}"
    v = verify_frame(url, timeout=10.0)
    if not v["ok"]:
        return {"ok": False, "reason_code": "NO_VIDEO", "fix": "No picture from this USB camera. Check it is plugged in and not used by another app.",
                "attempts": [{"method": "usb", "index": index, "result": "NO_VIDEO"}]}
    return {"ok": True, "reason_code": None, "fix": None, "rtsp_url": url, "rtsp_url_masked": url, "path": url,
            "path_source": "usb", "attempts": [{"method": "usb", "index": index, "result": "OK"}], "verification": v}
