"""Phase 3: live view in the browser.

The browser asks for the newest JPEG frame a few times a second with its normal login header (no token in
a URL, no request held open). Frames come from one of two places:

* agent relay - the camera's edge agent already reads every frame; while someone is watching, it sends
  about 4 frames a second to the server. This works when the server is in the cloud and the camera is
  behind the shop's router (the agent only makes outbound connections).
* direct - a camera with no edge agent, reachable from the server itself (a server on the shop PC). One
  shared reader per camera reads every frame, so the picture never falls behind, however many people
  watch, and stops shortly after the last viewer leaves.

When the organisation has face blur on, every frame is blurred here, on the server, before anyone sees
it; if the face detector cannot run, the whole frame is blurred instead (it fails closed).
Frames are kept in memory only, for the current process (the server runs one process; see DECISIONS).
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

import cv2
import numpy as np
from flask import Blueprint, Response, current_app, jsonify, request
from flask_jwt_extended import get_jwt, jwt_required

from backend.app.extensions import db
from backend.app.models import Camera, Organization
from edge_core.crypto import decrypt_secret
from edge_core.stream import ConnectionTestResult, grab_snapshot

logger = logging.getLogger(__name__)
live_bp = Blueprint("live_view", __name__)

VIEWER_TTL_S = 10.0       # a camera stays live this long after the last frame request
FRAME_INTERVAL_S = 0.25   # about 4 frames a second
FRAME_MAX_BYTES = 1_000_000
LIVE_MAX_WIDTH = 960
MAX_WAIT_S = 2.0          # a frame request waits at most this long for a newer frame
# Phase 11 data saver (phones on mobile data): a smaller, lower-quality copy of the same frame, made once per frame.
SAVER_WIDTH = 480
SAVER_QUALITY = 50
_saver_cache: dict[int, tuple[int, bytes]] = {}
_saver_lock = threading.Lock()


def saver_jpeg(cam_id: int, seq: int, jpeg: bytes) -> bytes:
    """The data-saver copy of frame ``seq``; built once and shared by every phone watching in that mode."""
    with _saver_lock:
        hit = _saver_cache.get(cam_id)
        if hit and hit[0] == seq:
            return hit[1]
    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return jpeg
    h, w = img.shape[:2]
    if w > SAVER_WIDTH:
        img = cv2.resize(img, (SAVER_WIDTH, int(round(h * SAVER_WIDTH / w))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), SAVER_QUALITY])
    small = buf.tobytes() if ok and len(buf) < len(jpeg) else jpeg
    with _saver_lock:
        _saver_cache[cam_id] = (seq, small)
    return small


def encode_live_jpeg(frame: np.ndarray, blur: bool, quality: int = 70) -> bytes:
    """Downscale to LIVE_MAX_WIDTH, blur faces if asked (whole frame if the detector cannot run)."""
    h, w = frame.shape[:2]
    if w > LIVE_MAX_WIDTH:
        frame = cv2.resize(frame, (LIVE_MAX_WIDTH, int(round(h * LIVE_MAX_WIDTH / w))), interpolation=cv2.INTER_AREA)
    if blur:
        frame = blur_or_hide(frame)
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise ValueError("could not encode frame")
    return buf.tobytes()


def blur_or_hide(frame: np.ndarray) -> np.ndarray:
    from edge_core.privacy import _get_face_cascade, blur_faces

    if _get_face_cascade().empty():
        return cv2.GaussianBlur(frame, (0, 0), 25)
    out, _ = blur_faces(frame)
    return out


@dataclass
class _Live:
    viewer_seen: float = 0.0
    seq: int = 0
    jpeg: bytes = b""
    frame_at: float = 0.0
    source: str = ""
    grabbing: bool = False
    error: str = ""


class LiveHub:
    """Newest frame per camera, who is watching, and the direct readers. Thread-safe."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._cond = threading.Condition()
        self._cams: dict[int, _Live] = {}

    def _get(self, cam_id: int) -> _Live:
        return self._cams.setdefault(int(cam_id), _Live())

    def touch(self, cam_id: int) -> None:
        with self._cond:
            st = self._get(cam_id)
            now = self._clock()
            if now - st.viewer_seen > VIEWER_TTL_S:
                # Nobody was watching: the frame kept from last time is old. A new viewer waits for a fresh one
                # instead of being shown a stale picture labelled LIVE.
                st.jpeg, st.error = b"", ""
            st.viewer_seen = now

    def watching(self, cam_id: int) -> bool:
        with self._cond:
            st = self._cams.get(int(cam_id))
            return bool(st and self._clock() - st.viewer_seen <= VIEWER_TTL_S)

    def wanted(self, cam_ids: list[int]) -> list[int]:
        return [c for c in cam_ids if self.watching(c)]

    def put(self, cam_id: int, jpeg: bytes, source: str) -> int:
        with self._cond:
            st = self._get(cam_id)
            st.seq += 1
            st.jpeg, st.frame_at, st.source, st.error = jpeg, self._clock(), source, ""
            self._cond.notify_all()
            return st.seq

    def newest(self, cam_id: int) -> int:
        with self._cond:
            return self._get(cam_id).seq

    def fail(self, cam_id: int, error: str) -> None:
        with self._cond:
            self._get(cam_id).error = error
            self._cond.notify_all()

    def get(self, cam_id: int, after: int, wait_s: float) -> tuple[Optional[tuple[int, bytes, float, str]], str]:
        """(seq, jpeg, age_s, source) of a frame newer than `after`, waiting up to wait_s; or (None, error)."""
        deadline = time.monotonic() + max(0.0, wait_s)
        with self._cond:
            while True:
                st = self._cams.get(int(cam_id))
                if st and st.seq > after and st.jpeg:
                    return (st.seq, st.jpeg, max(0.0, self._clock() - st.frame_at), st.source), ""
                if st and st.error:
                    return None, st.error
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None, ""
                self._cond.wait(remaining)

    def stop_all(self, timeout: float = 5.0) -> bool:
        """Forget every viewer so each direct reader stops and releases its camera; True if all stopped."""
        with self._cond:
            for st in self._cams.values():
                st.viewer_seen = float("-inf")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._cond:
                if not any(st.grabbing for st in self._cams.values()):
                    return True
            time.sleep(0.02)
        return False

    def start_direct(self, cam_id: int, url: str, blur: bool,
                     open_capture: Callable[[str], Any] = cv2.VideoCapture) -> bool:
        """Start the shared reader for a camera with no edge agent; False if one is already running."""
        with self._cond:
            st = self._get(cam_id)
            if st.grabbing:
                return False
            st.grabbing, st.error = True, ""
        threading.Thread(target=self._grab_loop, args=(int(cam_id), url, blur, open_capture),
                         name=f"live-direct-{cam_id}", daemon=True).start()
        return True

    def _grab_loop(self, cam_id: int, url: str, blur: bool, open_capture: Callable[[str], Any]) -> None:
        cap = None
        try:
            cap = open_capture(url)
            if not cap.isOpened():
                self.fail(cam_id, "The camera did not answer. Check that it is on and on the same network.")
                return
            last = 0.0
            while self.watching(cam_id):
                ok, frame = cap.read()  # read every frame, so the picture never falls behind
                if not ok or frame is None:
                    self.fail(cam_id, "The camera stopped sending pictures.")
                    return
                now = time.monotonic()
                if now - last >= FRAME_INTERVAL_S:
                    self.put(cam_id, encode_live_jpeg(frame, blur), "direct")
                    last = now
        except Exception as exc:  # never take the server down with a camera problem
            logger.warning("Live view for camera %s stopped: %s", cam_id, type(exc).__name__)
            self.fail(cam_id, "Live view stopped because of an error reading the camera.")
        finally:
            if cap is not None:
                cap.release()
            with self._cond:
                self._get(cam_id).grabbing = False


def hub() -> LiveHub:
    ext = current_app.extensions
    if "live_hub" not in ext:
        ext["live_hub"] = LiveHub()
    return ext["live_hub"]


def _camera(cam_id: int) -> Optional[Camera]:
    from backend.app.branches import camera_visible

    cam = Camera.query.filter_by(id=cam_id, organization_id=int(get_jwt()["org_id"])).first()
    return cam if camera_visible(cam) else None


def _blur_on(org_id: int) -> bool:
    org = db.session.get(Organization, org_id)
    return bool(org is None or org.privacy_blur_default)


def live_mode(cam: Camera) -> tuple[str, Optional[str]]:
    """('agent' | 'direct', None) or ('unavailable', reason)."""
    from backend.app.edge_routes import camera_agent

    agent = camera_agent(cam)
    if agent is not None:
        if agent.is_online():
            return "agent", None
        return "unavailable", "This camera's CamTrack box is offline, so live view is not available right now."
    return "direct", None


def camera_frame(cam: Camera, timeout_seconds: float = 8.0) -> tuple[Optional[np.ndarray], ConnectionTestResult]:
    """One fresh picture of a camera, for zones, checks and the Test button.

    A camera that a shop PC runs is asked for through that PC, like the live view: a server on the internet cannot reach
    a camera behind the shop's router. Such a picture has faces already blurred when the shop has blur on. Only a camera
    without a shop PC is opened by the server itself."""
    mode, reason = live_mode(cam)
    if mode == "direct":
        return grab_snapshot(decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"]), timeout_seconds=timeout_seconds)
    if mode == "unavailable":
        return None, ConnectionTestResult(success=False, reason_code="BOX_OFFLINE", fix_message=reason)
    h, cam_id = hub(), cam.id
    h.touch(cam_id)
    db.session.commit()  # hand the database connection back while waiting for the shop PC
    frame, _error = h.get(cam_id, h.newest(cam_id), timeout_seconds)
    img = cv2.imdecode(np.frombuffer(frame[1], np.uint8), cv2.IMREAD_COLOR) if frame else None
    if img is None:
        return None, ConnectionTestResult(success=False, reason_code="NO_FRAMES",
                                          fix_message="The CamTrack box is online but sent no picture from this camera. Check the camera's power and cable.")
    return img, ConnectionTestResult(success=True, width=img.shape[1], height=img.shape[0])


@live_bp.post("/api/cameras/<int:camera_id>/live/start")
@jwt_required()
def live_start(camera_id: int):
    cam = _camera(camera_id)
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    mode, reason = live_mode(cam)
    if mode == "unavailable":
        return jsonify({"error": reason, "mode": mode}), 409
    h = hub()
    h.touch(cam.id)
    if mode == "direct":
        url = decrypt_secret(cam.rtsp_url_encrypted, current_app.config["FERNET_KEY"])
        h.start_direct(cam.id, url, _blur_on(cam.organization_id),
                       open_capture=current_app.config.get("LIVE_OPEN_CAPTURE") or cv2.VideoCapture)
    return jsonify({"camera_id": cam.id, "mode": mode, "poll_ms": int(FRAME_INTERVAL_S * 1000),
                    "frame_url": f"/api/cameras/{cam.id}/live/frame",
                    "face_blur": _blur_on(cam.organization_id)})


@live_bp.get("/api/cameras/<int:camera_id>/live/frame")
@jwt_required()
def live_frame(camera_id: int):
    cam = _camera(camera_id)
    if not cam:
        return jsonify({"error": "Camera not found"}), 404
    try:
        after = int(request.args.get("after") or 0)
        wait = min(MAX_WAIT_S, max(0.0, float(request.args.get("wait") or MAX_WAIT_S)))
    except ValueError:
        return jsonify({"error": "after and wait must be numbers"}), 400
    h = hub()
    h.touch(cam.id)
    frame, error = h.get(cam.id, after, wait)
    if frame is None:
        if error:
            return jsonify({"error": error}), 502
        return Response(status=204, headers={"Cache-Control": "no-store"})
    seq, jpeg, age, source = frame
    saver = request.args.get("size") == "small"
    if saver:
        jpeg = saver_jpeg(cam.id, seq, jpeg)
    return Response(jpeg, mimetype="image/jpeg", headers={
        "Cache-Control": "no-store", "X-Frame-Seq": str(seq), "X-Frame-Age-Ms": str(int(age * 1000)),
        "X-Frame-Source": source, "X-Frame-Size": "small" if saver else "normal"})


@live_bp.post("/api/edge/cameras/<int:camera_id>/live-frame")
def agent_live_frame(camera_id: int):
    """The edge agent sends the newest frame of a camera someone is watching."""
    from backend.app.edge_routes import _authenticate_agent

    agent = _authenticate_agent()
    if not agent:
        return jsonify({"error": "Invalid or missing edge API key"}), 401
    from backend.app.edge_routes import _agent_cameras

    cam = next((c for c in _agent_cameras(agent) if c.id == camera_id), None)
    if cam is None or (cam.edge_agent_id is not None and cam.edge_agent_id != agent.id):
        return jsonify({"error": "Camera not found for this agent"}), 404
    data = request.get_data(cache=False)
    if not data or len(data) > FRAME_MAX_BYTES or data[:2] != b"\xff\xd8":
        return jsonify({"error": "Send one JPEG frame of at most 1 MB"}), 400
    h = hub()
    if not h.watching(cam.id):
        return jsonify({"continue": False})
    # The agent blurs faces before sending when the shop has blur on; frames from an agent that did not say so
    # are blurred here, so nothing unblurred is shown.
    if _blur_on(cam.organization_id) and request.headers.get("X-Faces-Blurred") != "1":
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return jsonify({"error": "Send one JPEG frame of at most 1 MB"}), 400
        data = encode_live_jpeg(img, True)
    h.put(cam.id, data, "agent")
    return jsonify({"continue": True})
