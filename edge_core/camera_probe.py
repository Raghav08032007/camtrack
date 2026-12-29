"""Find a working stream for one camera using ONE owner-supplied username/password.

Order: ONVIF GetStreamUri (asks the camera) -> brand library -> generic paths -> ONVIF on the usual ports,
for a device that did not announce ONVIF. A pasted rtsp:// link is used exactly as given.
Stops at the first wrong-password answer so NVRs do not lock the account.
Never tries default or guessed passwords: only the credentials passed in.
"""

from __future__ import annotations

import base64
import time
from typing import Any, Optional
from urllib.parse import urlparse

import cv2

from edge_core.crypto import mask_path_secrets, mask_rtsp_url
from edge_core.health import compute_blur_variance, compute_brightness
from edge_core.onvif_client import OnvifError, find_service, resolve_stream
from edge_core.placement import analyze_camera_placement
from edge_core.rtsp_client import classify, rtsp_request
from edge_core.rtsp_library import build_url, candidate_paths, parse_stream_link
from edge_core.usb_camera import UsbView, looks_empty, usb_url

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
    "LINK_NOT_FOUND": "The camera answered, but it has no video at this link. Check the part of the link after the IP address.",
    "NO_VIDEO": "The stream opened but no video arrived. Switch the camera stream to H.264, or try the sub-stream.",
    "USB_NOT_FOUND": "No picture from this USB device. Check it is plugged in and not used by another app.",
    "EMPTY_CELL": "This part of the DVR screen is blank, so it was left out.",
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
            cap = UsbView(url)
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
        "empty": looks_empty(frame),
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
    exact: bool = False,
) -> dict[str, Any]:
    """`exact`: try only `custom_path` (the owner gave the full address, so another picture would be the wrong one).

    Return {ok, reason_code, fix, rtsp_url (secret), rtsp_url_masked, path, source, attempts, verification}."""
    attempts: list[dict[str, Any]] = []
    onvif_device: dict[str, str] = {}
    onvif_cameras: Optional[int] = None  # how many cameras the device itself reports
    candidates: list[dict[str, Any]] = []

    # 1. Ask the camera (ONVIF). A wrong password here ends the probe.
    for xaddr in (onvif_xaddrs or [])[:1]:
        try:
            res = resolve_stream(xaddr, username, password, stream=stream, channel=channel)
            onvif_device, onvif_cameras = res["device"], res["cameras"]
            candidates.append(_onvif_candidate(res))
            attempts.append({"method": "onvif", "result": "OK"})
        except OnvifError as exc:
            attempts.append({"method": "onvif", "result": exc.code})
            if exc.code == "AUTH_FAILED":
                return _fail("WRONG_PASSWORD", attempts, onvif_device)

    brand_hint = brand or (onvif_device.get("Manufacturer") or None)
    if custom_path:
        candidates.insert(0, {"brand": "custom", "path": custom_path, "verified": "owner", "source": "owner-entered"})
    if not exact:
        candidates += candidate_paths(brand_hint, channel=channel, stream=stream, max_paths=MAX_PATH_ATTEMPTS)

    port_default = int(rtsp_port or 554)
    dead_ports: set[int] = set()
    live_ports: set[int] = set()
    tried: set[tuple[int, str]] = set()
    queue = candidates[:MAX_PATH_ATTEMPTS + 2]
    asked_again = bool(onvif_xaddrs) or exact
    while queue or (live_ports and not asked_again):
        if not queue:
            # 2. The login worked but no known path did (an unlisted brand): ask on the usual ONVIF ports.
            asked_again = True
            found = _ask_onvif(ip, username, password, stream, channel, attempts)
            if found is None:
                break
            onvif_device, onvif_cameras = found["device"], found["cameras"]
            brand_hint = brand_hint or onvif_device.get("Manufacturer") or None
            queue.append(found["candidate"])
        cand = queue.pop(0)
        port = int(cand.get("port") or port_default)
        if (port, cand["path"]) in tried or port in dead_ports:
            continue
        tried.add((port, cand["path"]))
        url = build_url(ip, cand["path"], username, password, port)
        outcome = classify(rtsp_request(url, "DESCRIBE", timeout=3.0))
        attempts.append({"method": "rtsp", "path": mask_path_secrets(cand["path"]), "port": port, "result": outcome})
        if outcome == "OK":
            result: dict[str, Any] = {
                "ok": True, "reason_code": None, "fix": None, "rtsp_url": url, "rtsp_url_masked": mask_rtsp_url(url),
                "path": mask_path_secrets(cand["path"]), "port": port, "path_source": cand["brand"], "path_verified": cand["verified"],
                "brand": brand_hint, "onvif_device": onvif_device, "onvif_cameras": onvif_cameras,
                "attempts": attempts,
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
    return _fail("LINK_NOT_FOUND" if exact else "UNKNOWN_STREAM_PATH", attempts, onvif_device)


def _ask_onvif(ip: str, username: str, password: str, stream: str, channel: int,
               attempts: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Look for ONVIF on a device that did not announce it. RTSP already accepted the login, so a refusal here
    means a separate ONVIF login, not a wrong password: it is recorded and never retried."""
    xaddr = find_service(ip)
    if not xaddr:
        return None
    try:
        res = resolve_stream(xaddr, username, password, stream=stream, channel=channel)
    except OnvifError as exc:
        attempts.append({"method": "onvif", "result": exc.code})
        return None
    attempts.append({"method": "onvif", "result": "OK"})
    return {"device": res["device"], "cameras": res["cameras"], "candidate": _onvif_candidate(res)}


def _onvif_candidate(res: dict[str, Any]) -> dict[str, Any]:
    u = urlparse(res["rtsp_uri"])
    path = u.path + ((";" + u.params) if u.params else "") + (("?" + u.query) if u.query else "")
    return {"brand": "onvif", "path": path, "port": u.port or 554, "verified": "onvif", "source": "GetStreamUri"}


def probe_link(link: str, username: str = "", password: str = "", verify: bool = True) -> dict[str, Any]:
    """Check one pasted rtsp:// link. A login typed separately replaces the one inside the link."""
    parts = parse_stream_link(link)
    if parts is None:
        return {"ok": False, "reason_code": "UNKNOWN_STREAM_PATH", "fix": FIXES["UNKNOWN_STREAM_PATH"], "attempts": []}
    if not username:
        username, password = parts["username"], parts["password"]
    return probe_camera(parts["ip"], username, password, rtsp_port=parts["port"], custom_path=parts["path"],
                        verify=verify, exact=True)


def _fail(code: str, attempts: list[dict[str, Any]], device: dict[str, str]) -> dict[str, Any]:
    return {"ok": False, "reason_code": code, "fix": FIXES[code], "attempts": attempts, "onvif_device": device}


def probe_usb(index: int, grid: int = 1, cell: int = 1) -> dict[str, Any]:
    """Check a USB camera, or one camera of a `grid` x `grid` DVR screen on an HDMI capture stick."""
    url = usb_url(index, grid, cell)
    v = verify_frame(url, timeout=30.0)
    code = "USB_NOT_FOUND" if not v["ok"] else "EMPTY_CELL" if grid > 1 and v["empty"] else None
    attempts = [{"method": "usb", "index": index, "result": code or "OK"}]
    if code:
        return {"ok": False, "reason_code": code, "fix": FIXES[code], "attempts": attempts}
    return {"ok": True, "reason_code": None, "fix": None, "rtsp_url": url, "rtsp_url_masked": url, "path": url,
            "path_source": "usb", "attempts": attempts, "verification": v}
