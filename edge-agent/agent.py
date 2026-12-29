"""CamTrack Edge Agent: camera capture, detector, zones, clips, retry queue, and LAN onboarding jobs.

All connections are outbound (HTTPS to the CamTrack cloud); the shop network needs no open ports.
"""

import argparse
import json
import logging
import os
import sys
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import cv2
import requests
import yaml

from analyzers import AnalyzerPipeline
from buffer import CLIP_FORMATS, DEFAULT_CLIP_FORMAT, PostEventClipRecorder, RollingClipBuffer, blur_frame, blur_video
from detector import OnnxDetector
from queue_db import EventRetryQueue
from recorder import CameraRecorder, RecordingStore
from tracker import ByteTracker

from edge_core.camera_probe import probe_camera, probe_link, probe_usb
from edge_core.discovery import discover_devices, find_device
from edge_core.health import CameraHealthMonitor, StreamRateWatchdog
from edge_core.plate_reader import load_reader
from edge_core.rtsp_client import classify, rtsp_request
from edge_core.usb_camera import UsbView

AGENT_VERSION = "1.2.0"
HEALTH_CHECK_SECONDS = 30.0
RELOCATE_AFTER_FAILURES = 3

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

OPEN_TIMEOUT_MS = 10_000  # give up opening a camera stream after this long
READ_TIMEOUT_MS = 8_000   # a stream that sends nothing for this long is treated as broken
STALL_OFFLINE_S = 10.0    # report a camera offline if it sent fewer than STALL_MIN_FRAMES pictures in this long
STALL_MIN_FRAMES = 2      # one stray picture is not a live stream (see DECODE_THREADS)
# FFmpeg's decoder holds back one picture per thread and hands one out each time a read times out. With its default
# (one thread per CPU core, 16 on the test laptop) a stream that went silent kept "delivering" pictures for 16 s, and
# 16 held pictures at 15 a second put each picture about 1 s behind the camera. One thread holds back one picture.
DECODE_THREADS = 1
MAX_RETRY_WAIT_S = 8.0    # an unreachable camera is retried at least this often, so it is back soon after it returns


def retry_wait(failures: int) -> float:
    """Seconds to wait before the next attempt to open a camera that failed `failures` times in a row."""
    return min(MAX_RETRY_WAIT_S, 2.0 ** max(0, failures - 1))


def should_log_retry(failures: int) -> bool:
    """Log the 1st, 2nd, 4th, 8th ... failure, then every 100th, so a dead camera does not flood the log."""
    return failures & (failures - 1) == 0 or failures % 100 == 0
logger = logging.getLogger("edge-agent")


class CameraWorker(threading.Thread):
    def __init__(
        self,
        cam_cfg: dict[str, Any],
        detector: Any,
        queue_db: EventRetryQueue,
        sample_fps: float = 5.0,
        cooldown_seconds: float = 30.0,
        recorder: Optional[CameraRecorder] = None,
        test_event_seconds: float = 0.0,
    ) -> None:
        super().__init__(daemon=True)
        self.recorder = recorder
        self._rec_last = 0.0
        # Soak tests only (off unless the config sets test_events_every_seconds): a "Test alert" on a timer,
        # sent through the same queue, clip and upload path as a real alert. Never a detection.
        self.test_event_seconds = max(0.0, float(test_event_seconds or 0.0))
        self._last_test_event = time.monotonic()
        self.cam_cfg = cam_cfg
        self.detector = detector
        self.queue_db = queue_db
        self.sample_fps = sample_fps
        self.cooldown_seconds = cooldown_seconds

        self.camera_id: int = int(cam_cfg["id"])
        self.zones: list[dict[str, Any]] = cam_cfg.get("zones") or []
        self.frame_skip: int = max(1, int(cam_cfg.get("frame_skip", 1)))
        self._frame_idx: int = 0
        self.tracker = ByteTracker()
        self.buffer = RollingClipBuffer(fps=sample_fps, pre_seconds=5.0)
        self.post_recorder = PostEventClipRecorder(
            fps=sample_fps,
            post_seconds=float(cam_cfg.get("post_event_seconds", 10.0)),
            on_ready=self._enqueue_recorded_clip,
            clip_format=str(cam_cfg.get("clip_format") or DEFAULT_CLIP_FORMAT),
        )
        self.analyzer_pipeline = AnalyzerPipeline(
            site_config=cam_cfg.get("analyzer_config"),
            enable_experimental=cam_cfg.get("experimental_analyzers"),
            cooldown_seconds=cooldown_seconds,
        )
        self.plate_reader = None  # from /api/edge/config plate_reading + an installed reader (none ships yet)

        self.status = "offline"
        self.measured_fps = 0.0
        self.error_count = 0
        self.resolution = ""
        self.frames_read = 0
        self.last_frame_at = 0.0  # time.monotonic() of the last picture read
        self.connected_at = 0.0  # time.monotonic() when the stream was last opened
        self._recent_frames: deque[float] = deque(maxlen=8)  # arrival times of the latest pictures
        self.stream_fps = 0.0
        self.read_failures = 0
        self.reconnects = 0
        self.stalls = 0  # reconnects forced because the stream slowed to a trickle
        self.rate_watchdog = StreamRateWatchdog()
        self.health = CameraHealthMonitor()
        self.health_report: dict[str, Any] = {"state": "offline"}
        self._last_health = 0.0
        self.locator: Any = None  # DeviceLocator, set by run_agent
        self.on_relocated: Any = None  # callback(camera_id, new_ip, identity)
        self._stop_event = threading.Event()
        # live view: while live_until is in the future, the newest frame is kept for the LiveRelay
        self.live_until = 0.0
        self.live_frame: Optional[tuple[Any, int]] = None
        self.privacy_blur = False  # the shop's face-blur setting, from /api/edge/config

    def stop(self) -> None:
        self._stop_event.set()
        if self.recorder is not None:
            self.recorder.stop()

    def _open_capture(self) -> cv2.VideoCapture:
        url = self._normalized_url()
        if url.startswith("usb://"):
            return UsbView(url)  # shared: a DVR screen on one capture stick can be several cameras
        os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp|stimeout;8000000"
        # OpenCV's own limits (default 30 s each, and a silent link was retried three times, so a pulled cable
        # went unnoticed for about 90 s in the Phase 3 soak).
        return cv2.VideoCapture(url, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, OPEN_TIMEOUT_MS,
                                                      cv2.CAP_PROP_READ_TIMEOUT_MSEC, READ_TIMEOUT_MS,
                                                      cv2.CAP_PROP_N_THREADS, DECODE_THREADS])

    def note_frame(self, now: float) -> None:
        self.last_frame_at = now
        self._recent_frames.append(now)

    def reported_status(self, now: Optional[float] = None) -> str:
        """The status sent to the server. A camera that sent fewer than STALL_MIN_FRAMES pictures in the last
        STALL_OFFLINE_S is offline even while the read call is still waiting (a pulled cable gives silence, not an
        error). A stream that was just opened is given STALL_OFFLINE_S to start."""
        now = time.monotonic() if now is None else now
        if self.status == "online" and now - self.connected_at > STALL_OFFLINE_S:
            recent = sum(1 for t in self._recent_frames if now - t <= STALL_OFFLINE_S)
            if recent < STALL_MIN_FRAMES:
                return "offline"
        return self.status

    def _try_relocate(self) -> bool:
        """Re-find the camera by MAC / ONVIF id after a DHCP change and point the stream at the new IP."""
        mac, onvif_id = self.cam_cfg.get("mac_address"), self.cam_cfg.get("onvif_id")
        url = self.cam_cfg["rtsp_url"]
        if not self.locator or not (mac or onvif_id) or not url.startswith("rtsp"):
            return False
        dev = find_device(self.locator.devices(), mac=mac, onvif_id=onvif_id)
        old = urlparse(url)
        if not dev or dev["ip"] == old.hostname:
            return False
        creds = old.netloc.rsplit("@", 1)[0] + "@" if "@" in old.netloc else ""
        port = f":{old.port}" if old.port else ""
        new_url = old._replace(netloc=f"{creds}{dev['ip']}{port}").geturl()
        if classify(rtsp_request(new_url, "DESCRIBE", timeout=3.0)) != "OK":
            return False
        logger.info("Cam %s moved %s -> %s; reconnecting", self.camera_id, old.hostname, dev["ip"])
        self.cam_cfg["rtsp_url"] = new_url
        if self.on_relocated:
            self.on_relocated(self.camera_id, dev["ip"], {"mac": dev.get("mac"), "onvif_id": dev.get("onvif_id")})
        return True

    def _health_tick(self, frame: Any) -> None:
        now = time.time()
        if frame is not None and now - self._last_health < HEALTH_CHECK_SECONDS:
            return
        self._last_health = now
        self.health_report = self.health.check(frame)

    def _normalized_url(self) -> str:
        url = self.cam_cfg["rtsp_url"]
        parsed = urlparse(url)
        if parsed.hostname and parsed.hostname.lower() == "localhost":
            url = url.replace("://localhost", "://127.0.0.1", 1).replace("@localhost", "@127.0.0.1", 1)
        return url

    def run(self) -> None:
        interval = 1.0 / max(1.0, self.sample_fps)

        failures = 0
        while not self._stop_event.is_set():
            cap = self._open_capture()
            if not cap.isOpened():
                cap.release()
                self.status = "offline"
                self.error_count += 1
                failures += 1
                self._health_tick(None)
                if failures >= RELOCATE_AFTER_FAILURES and failures % RELOCATE_AFTER_FAILURES == 0 and self._try_relocate():
                    continue
                wait = retry_wait(failures)
                if should_log_retry(failures):
                    logger.warning("Cam %s unreachable (attempt %d); retrying in %.0fs", self.camera_id, failures, wait)
                self._stop_event.wait(wait)
                continue

            if failures:
                self.reconnects += 1
                self._last_health = 0.0  # re-check picture health on the first frame after reconnect
            failures = 0
            self.connected_at = time.monotonic()
            self._recent_frames.clear()
            self.status = "online"
            self.tracker = ByteTracker()
            self.analyzer_pipeline = AnalyzerPipeline(site_config=self.cam_cfg.get("analyzer_config"), enable_experimental=self.cam_cfg.get("experimental_analyzers"), cooldown_seconds=self.cooldown_seconds)
            self.analyzer_pipeline.plate_reader = self.plate_reader
            logger.info("Cam %s connected", self.camera_id)

            live = not os.path.isfile(self._normalized_url())
            next_due = 0.0
            win_start, win_read, win_proc = time.monotonic(), 0, 0
            self.rate_watchdog.reset()
            while not self._stop_event.is_set():
                ret, frame = cap.read()
                if not ret or frame is None:
                    self.status = "offline"
                    self.error_count += 1
                    self.read_failures += 1
                    failures = 1
                    break

                self.frames_read += 1
                win_read += 1
                now = time.monotonic()
                self.note_frame(now)
                if now < self.live_until:
                    # newest frame and its number (Windows' clock ticks every ~16 ms, too coarse to tell frames apart)
                    self.live_frame = (frame, self.frames_read)
                if self.recorder is not None and self.recorder.due(self._rec_last, now):
                    self.recorder.feed(frame, time.time())  # queued; encoding runs in the recorder's thread
                    self._rec_last = now
                if now - win_start >= 5.0:
                    self.stream_fps = round(win_read / (now - win_start), 1)
                    self.measured_fps = round(win_proc / (now - win_start), 1)
                    win_start, win_read, win_proc = now, 0, 0
                    if live and self.rate_watchdog.update(self.stream_fps):
                        logger.warning("Cam %s stream slowed to %.1f FPS (normal %.1f); reconnecting",
                                       self.camera_id, self.stream_fps, self.rate_watchdog.baseline or 0.0)
                        self.status = "degraded"
                        self.stalls += 1
                        failures = 1
                        break
                # Live streams: keep reading every frame so the decoder never falls behind,
                # but only process at sample_fps.
                if live and now < next_due:
                    continue
                # fixed schedule (not "now + interval") so 15 FPS in -> 5 FPS processed, not 3.75
                next_due = max(next_due + interval, now - interval)
                win_proc += 1

                self._health_tick(frame)
                h, w = frame.shape[:2]
                self.resolution = f"{w}x{h}"
                self.buffer.push(frame)
                self.post_recorder.feed(frame)
                self._frame_idx += 1

                if self._frame_idx % self.frame_skip == 0:
                    # Stationary people still matter to queue and coverage analytics.
                    try:
                        detections = self.detector.detect(frame)
                        tracked = self.tracker.update(detections)
                    except Exception as exc:
                        self.status = "degraded"
                        self.error_count += 1
                        logger.error("Cam %s inference failed: %s", self.camera_id, type(exc).__name__)
                        break
                    emitted = self.analyzer_pipeline.run(frame, detections, tracked, self.zones)
                    if emitted:
                        self._emit_analyzer_events(cap, frame, tracked, emitted, frame_read_at=now)

                if self.test_event_seconds and now - self._last_test_event >= self.test_event_seconds:
                    self._last_test_event = now
                    self._emit_analyzer_events(cap, frame, [], [{
                        "event_type": "test_alert", "severity": "low", "label": "Test alert", "confidence": 1.0,
                        "source": "timed_test",
                        "meta": {"test": True, "note": "Timed test event for a soak test, not a detection"},
                    }], frame_read_at=now)

                if not live:
                    elapsed = time.monotonic() - now
                    if elapsed < interval:
                        time.sleep(interval - elapsed)

            self.post_recorder.flush(wait=False)
            cap.release()

    def _enqueue_recorded_clip(self, payload: dict[str, Any], snap_bytes: bytes, clip_bytes: bytes) -> None:
        """Clip finished: attach it to the events already saved when they were detected."""
        row_ids = payload.get("row_ids")
        if row_ids is None:  # older call sites hand over a complete event
            self.queue_db.enqueue(payload, snap_bytes, clip_bytes)
            return
        for row_id in row_ids:
            self.queue_db.attach_clip(int(row_id), clip_bytes)
        logger.info("Cam %s clip ready for %d event(s) (%d bytes, %s)", self.camera_id, len(row_ids),
                    len(clip_bytes), payload.get("clip_format"))

    def _emit_analyzer_events(
        self, cap: cv2.VideoCapture, trigger_frame: Any, tracked: list[dict], events: list[dict[str, Any]],
        frame_read_at: Optional[float] = None,
    ) -> None:
        # Non-blocking: service flow is metadata-only (immediate enqueue);
        # media alerts schedule 10s post-event capture without pausing live tracking.
        media_events = [ev for ev in events if ev["event_type"] not in {"service_observation", "service_journey"}]
        blur = bool(self.privacy_blur and media_events)
        snap_src = blur_frame(trigger_frame) if blur else trigger_frame
        snap_bytes = self.buffer.snapshot_with_bboxes(snap_src, tracked) if media_events else b""
        pre_frames = list(self.buffer.frames) if media_events else []
        observed_at = datetime.now(timezone.utc).isoformat()
        # Phase 2 latency: time from reading the frame to raising the event (detector + tracker + analyzers)
        process_ms = round((time.monotonic() - frame_read_at) * 1000.0, 1) if frame_read_at is not None else None
        media_rows: list[int] = []
        for ev in events:
            flow = ev["event_type"] in {"service_observation", "service_journey"}
            payload = {
                "camera_id": self.camera_id, "source_uid": str(uuid.uuid4()), "occurred_at": observed_at,
                "type": ev["event_type"], "severity": ev["severity"],
                "meta_json": {"label": ev["label"], "confidence": ev["confidence"], "zone_id": ev.get("zone_id"),
                              **(ev.get("meta") or {}), "source": ev.get("source", "edge_onnx"),
                              **({"schema": "service_flow_v1"} if flow else {})},
            }
            if flow:
                self.queue_db.add(payload)
            else:
                if process_ms is not None:
                    payload["meta_json"]["latency"] = {"process_ms": process_ms}
                if blur:
                    payload["meta_json"]["faces_blurred"] = True
                # Saved now, with its snapshot: a crash during the post-event recording cannot lose it.
                media_rows.append(self.queue_db.add(payload, snap_bytes, clip_pending=True))
        if media_rows:  # one clip for every event raised on this frame
            self.post_recorder.schedule({"row_ids": media_rows}, snap_bytes, pre_frames, blur=blur)


# Refusals that will never succeed on retry. 401/403 (agent key) and 408/429/5xx are retried.
PERMANENT_REFUSALS = {400, 404, 409, 410, 422}


def _api_error(resp: Any) -> Optional[str]:
    """Our API answers refusals with JSON {"error": ...}; anything else (a proxy page) is retried."""
    try:
        body = resp.json()
    except Exception:
        return None
    return str(body.get("error")) if isinstance(body, dict) and body.get("error") else None


class UploadBackoff:
    """Pause between upload rounds after the server could not be reached (2, 4, 8 ... 20 s)."""

    MAX_DELAY = 20.0

    def __init__(self) -> None:
        self.failures = 0
        self.next_attempt = 0.0

    def ready(self, now: float) -> bool:
        return now >= self.next_attempt

    def fail(self, now: float, minimum: float = 0.0) -> float:
        self.failures += 1
        delay = max(minimum, min(self.MAX_DELAY, 2.0 ** self.failures))
        self.next_attempt = now + delay
        return delay

    def reset(self) -> None:
        self.failures, self.next_attempt = 0, 0.0


def upload_pending(queue_db: EventRetryQueue, backend_url: str, headers: dict[str, str],
                   post: Any = None, limit: int = 20, backoff: Optional[UploadBackoff] = None) -> dict[str, int]:
    """Send queued events oldest first. Returns what happened, for logs and tests.

    Sent rows are deleted; refused rows move to the agent's rejected list (never silently dropped);
    when the server cannot be reached, nothing is marked and the next round waits (backoff).
    """
    post = post or requests.post
    result = {"sent": 0, "retry": 0, "rejected": 0, "clip_dropped": 0, "auth_error": 0, "waiting": 0}
    now = time.time()
    if backoff is not None and not backoff.ready(now):
        result["waiting"] = 1
        return result
    for row_id, payload, snap_bytes, clip_bytes in queue_db.peek_all(limit=limit):
        files = {}
        if snap_bytes:
            files["snapshot"] = ("snapshot.jpg", snap_bytes, "image/jpeg")
        if clip_bytes:
            _, ext, mime = CLIP_FORMATS.get(payload.get("clip_format") or "mp4v", CLIP_FORMATS["mp4v"])
            files["clip"] = (f"clip{ext}", clip_bytes, mime)
        body = {**payload, "sent_at": datetime.now(timezone.utc).isoformat()}
        try:
            resp = post(f"{backend_url}/api/edge/events", headers=headers,
                        data={"payload": json.dumps(body)}, files=files, timeout=30)
        except Exception as exc:
            delay = backoff.fail(time.time()) if backoff is not None else 0.0
            logger.warning("Server unreachable (%s); queued events wait, next try in %.0fs", type(exc).__name__, delay)
            result["retry"] += 1
            break
        code = int(resp.status_code)
        if 200 <= code < 300:
            queue_db.delete(row_id)
            result["sent"] += 1
            if backoff is not None:
                backoff.reset()
        elif code == 413:
            queue_db.drop_clip(row_id, "server refused the clip as too large")
            result["clip_dropped"] += 1
        elif code in PERMANENT_REFUSALS and _api_error(resp) is not None:
            reason = _api_error(resp) or ""
            queue_db.reject(row_id, code, reason)
            logger.error("Server refused event seq %s (HTTP %s: %s); kept in the agent's rejected list",
                         (payload.get("delivery") or {}).get("seq"), code, reason)
            result["rejected"] += 1
        elif code in (401, 403):
            result["auth_error"] += 1
            if backoff is not None:
                backoff.fail(time.time(), minimum=15.0)
            logger.error("Server refused the agent key (HTTP %s); events stay queued. Pair the agent again.", code)
            break
        else:  # 408, 429, 5xx: this row waits longer; the round stops so a struggling server is not hammered
            queue_db.mark_retry(row_id, f"HTTP {code}")
            if backoff is not None:
                backoff.fail(time.time())
            result["retry"] += 1
            break
    return result


class LiveRelay(threading.Thread):
    """Sends the newest frame of each camera someone is watching to the server, about 4 a second.

    The server lists watched cameras in its reply to the command poll (every 2 s) and answers each frame
    with {"continue": false} once the last viewer has left, so nothing is sent when nobody is watching.
    """

    HOLD_S = 12.0  # keep sending this long after the server last said someone is watching

    def __init__(self, backend_url: str, headers: dict[str, str], workers: dict[int, "CameraWorker"],
                 fps: float = 4.0, post: Any = None) -> None:
        super().__init__(daemon=True, name="live-relay")
        self.backend_url, self.headers, self.workers = backend_url, headers, workers
        self.interval = 1.0 / max(0.5, fps)
        self.post = post or requests.post
        self.stop_event = threading.Event()
        self._sent_frame: dict[int, int] = {}

    def request(self, camera_ids: list[int]) -> None:
        now = time.monotonic()
        for cam_id in camera_ids:
            w = self.workers.get(int(cam_id))
            if w is not None:
                if w.live_until <= now:
                    logger.info("Live view started for cam %s", w.camera_id)
                w.live_until = max(w.live_until, now + self.HOLD_S)

    def send_once(self) -> int:
        """One round over the watched cameras; returns the number of frames sent."""
        sent = 0
        now = time.monotonic()
        for w in list(self.workers.values()):
            if w.live_until <= now or w.live_frame is None:
                continue
            frame, number = w.live_frame
            if self._sent_frame.get(w.camera_id) == number:
                continue  # no newer frame yet
            h, wd = frame.shape[:2]
            if wd > 960:
                frame = cv2.resize(frame, (960, int(round(h * 960 / wd))), interpolation=cv2.INTER_AREA)
            blurred = bool(getattr(w, "privacy_blur", False))
            if blurred:
                frame = blur_frame(frame)  # on the shop PC, before the picture leaves it
            ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
            if not ok:
                continue
            try:
                r = self.post(f"{self.backend_url}/api/edge/cameras/{w.camera_id}/live-frame", data=buf.tobytes(),
                              headers={**self.headers, "Content-Type": "image/jpeg",
                                       **({"X-Faces-Blurred": "1"} if blurred else {})}, timeout=5)
            except Exception as exc:
                logger.warning("Live frame for cam %s not sent: %s", w.camera_id, type(exc).__name__)
                continue
            if w.camera_id not in self._sent_frame:
                logger.info("First live frame for cam %s sent (HTTP %s)", w.camera_id, getattr(r, "status_code", "?"))
            self._sent_frame[w.camera_id] = number
            sent += 1
            try:
                keep = bool(r.json().get("continue")) if r.status_code == 200 else False
            except Exception:
                keep = False
            if keep:
                w.live_until = max(w.live_until, time.monotonic() + self.HOLD_S)
            else:
                w.live_until, w.live_frame = 0.0, None
                self._sent_frame.pop(w.camera_id, None)
                logger.info("Live view stopped for cam %s (nobody watching)", w.camera_id)
        return sent

    def run(self) -> None:
        next_at = time.monotonic()
        while not self.stop_event.is_set():
            self.send_once()
            # fixed schedule, so the time spent sending does not slow the picture rate
            next_at = max(next_at + self.interval, time.monotonic())
            self.stop_event.wait(max(0.0, next_at - time.monotonic()))


class DeviceLocator:
    """Shared, rate-limited LAN discovery cache (used for IP-change recovery)."""

    def __init__(self, min_interval: float = 120.0) -> None:
        self.min_interval = min_interval
        self._lock = threading.Lock()
        self._at = 0.0
        self._devices: list[dict[str, Any]] = []

    def devices(self, force: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            if force or time.time() - self._at >= self.min_interval:
                try:
                    self._devices = discover_devices()["devices"]
                except Exception as exc:
                    logger.warning("Discovery failed: %s", type(exc).__name__)
                self._at = time.time()
            return list(self._devices)


WEBM_MAGIC = b"\x1aE\xdf\xa3"


def export_recording(store: Optional[RecordingStore], payload: dict[str, Any], command_id: int,
                     backend_url: str, headers: dict[str, str], post: Any = None) -> dict[str, Any]:
    """Upload the recorded segments that cover the requested time (finished ones, then the one in progress)."""
    if store is None:
        return {"ok": False, "reason_code": "NOT_RECORDING", "fix": "Recording is off for this camera."}
    post = post or requests.post
    cam = int(payload["camera_id"])
    start = datetime.fromisoformat(str(payload["start"]).replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)
    end = datetime.fromisoformat(str(payload["end"]).replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)
    pieces = [(seg.path, seg.start, seg.end) for seg in store.overlapping(cam, start, end)]
    last_end = pieces[-1][2] if pieces else start
    if end > last_end:  # the segment being written now, if it covers the rest
        for part in sorted(store.root.glob(f"cam_{cam}/*/*.part.webm")):
            try:
                day = datetime.strptime(part.parent.name, "%Y-%m-%d")
                p_start = day.replace(hour=int(part.name[:2]), minute=int(part.name[2:4]), second=int(part.name[4:6]))
            except ValueError:
                continue
            if p_start < end:
                pieces.append((part, p_start, datetime.now(timezone.utc).replace(tzinfo=None)))
    if not pieces:
        return {"ok": False, "reason_code": "NO_FOOTAGE", "fix": "Nothing was recorded on this camera at that time."}
    sent, in_progress, blur_failed = 0, 0, 0
    blur = bool(payload.get("blur", True))  # Phase 12: an old server that does not say gets blurred footage
    for path, p_start, p_end in pieces:
        try:
            data = path.read_bytes()
            if not data.startswith(WEBM_MAGIC):
                # The segment being written is often still empty on disk: the encoder writes in 1 MB blocks, and a
                # minute of review-quality video is smaller than that. It is sent once it is finished.
                in_progress += 1
                continue
            if blur:
                data = blur_video(data)
                if not data.startswith(WEBM_MAGIC):
                    blur_failed += 1  # never send footage unblurred when the shop asked for blur
                    logger.warning("Could not blur footage segment %s; not sent", path.name)
                    continue
            r = post(f"{backend_url}/api/edge/recordings", headers=headers, timeout=120,
                     data={"command_id": str(command_id), "camera_id": str(cam),
                           "start": p_start.isoformat() + "Z", "end": p_end.isoformat() + "Z"},
                     files={"segment": (path.name.replace(".part", ""), data, "video/webm")})
            if r.status_code in (200, 201):
                sent += 1
            else:
                logger.warning("Server refused footage segment %s (HTTP %s)", path.name, r.status_code)
        except Exception as exc:
            logger.warning("Footage upload failed: %s", type(exc).__name__)
    out: dict[str, Any] = {"ok": sent > 0, "segments_sent": sent, "segments_found": len(pieces), "faces_blurred": blur}
    if in_progress:
        out["segments_still_recording"] = in_progress
    if blur_failed:
        out["segments_not_blurred"] = blur_failed
    if not sent and blur_failed:
        out.update({"reason_code": "BLUR_FAILED", "fix": "The footage could not be blurred, so it was not sent."})
    elif not sent:
        out.update({"reason_code": "STILL_RECORDING", "fix": "That minute is still being recorded. Try again in a minute."}
                   if in_progress == len(pieces) else
                   {"reason_code": "UPLOAD_FAILED", "fix": "The footage could not be sent to the server."})
    return out


def run_command(kind: str, payload: dict[str, Any], locator: DeviceLocator,
                context: Optional[dict[str, Any]] = None) -> tuple[dict[str, Any], str | None]:
    """Execute one job on the LAN. Returns (result, secret stream URL or None)."""
    ctx = context or {}
    if kind == "export_recording":
        return export_recording(ctx.get("store"), payload, int(ctx.get("command_id") or 0),
                                ctx.get("backend_url", ""), ctx.get("headers") or {}), None
    if kind == "discover":
        res = discover_devices(network=payload.get("network") or None)
        locator._devices, locator._at = res["devices"], time.time()
        return {"ok": True, **res}, None
    if kind == "probe":
        if "usb_index" in payload:
            res = probe_usb(int(payload["usb_index"]), int(payload.get("grid") or 1), int(payload.get("cell") or 1))
        elif payload.get("stream_url"):
            res = probe_link(str(payload["stream_url"]), str(payload.get("username") or ""), str(payload.get("password") or ""))
        else:
            res = probe_camera(
                ip=str(payload["ip"]),
                username=str(payload.get("username") or ""),
                password=str(payload.get("password") or ""),
                brand=payload.get("brand") or None,
                onvif_xaddrs=payload.get("onvif_xaddrs") or None,
                rtsp_port=int(payload["rtsp_port"]) if payload.get("rtsp_port") else None,
                channel=int(payload.get("channel") or 1),
                stream=payload.get("stream") or "main",
                custom_path=payload.get("custom_path") or None,
            )
        secret = res.pop("rtsp_url", None)
        res["ip"] = payload.get("ip")
        res["mac"] = payload.get("mac")
        res["onvif_id"] = payload.get("onvif_id")
        return res, secret
    return {"ok": False, "reason_code": "UNKNOWN_COMMAND"}, None


class ConfigRevision:
    """Camera-list fingerprint from the server. The command poll (every 3 s) compares it with the list the
    agent last loaded, so a camera the owner just added starts within seconds instead of at the next
    periodic refresh. Servers that do not send a fingerprint keep the periodic refresh only."""

    def __init__(self) -> None:
        self.loaded: Optional[str] = None
        self.changed = threading.Event()

    def note_loaded(self, rev: Optional[str]) -> None:
        self.loaded = rev

    def note_server(self, rev: Optional[str]) -> None:
        if rev and rev != self.loaded:
            self.changed.set()


def clock_sample(response_json: Any, sent_at: float, got_at: float) -> Optional[dict[str, float]]:
    """Clock offset (server minus this PC, seconds) from one heartbeat round trip: the server stamped its reply
    somewhere between sending and receiving, so the error is at most half the round trip."""
    try:
        stamp = str(response_json.get("received_at") or "")
        server = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if server.tzinfo is None:
            server = server.replace(tzinfo=timezone.utc)
    except (AttributeError, TypeError, ValueError):
        return None
    rtt = got_at - sent_at
    if rtt < 0:
        return None
    return {"offset": round(server.timestamp() - (sent_at + got_at) / 2, 3), "rtt": round(rtt, 3)}


def _heartbeat_due(statuses: dict[int, str], last_reported: Optional[dict[int, str]], last_hb: float, now: float,
                   interval: float, min_gap: float = 3.0) -> bool:
    """Send a heartbeat on schedule, and as soon as any camera's status changed (new, online, offline, degraded,
    removed), but at most once every min_gap seconds so a flapping camera cannot flood the server."""
    if last_reported is None or now - last_hb >= interval:
        return True
    return statuses != last_reported and now - last_hb >= min_gap


def _command_loop(backend_url: str, headers: dict[str, str], locator: DeviceLocator, stop: threading.Event,
                  poll_seconds: float = 2.0, revision: Optional[ConfigRevision] = None,
                  relay: Optional[LiveRelay] = None, recordings: Optional[dict[str, Any]] = None) -> None:
    while not stop.is_set():
        try:
            r = requests.get(f"{backend_url}/api/edge/commands", headers=headers, timeout=10)
            data = r.json() if r.ok else {}
            commands = data.get("commands", [])
            if revision is not None:
                revision.note_server(data.get("config_rev"))
            if relay is not None and data.get("live_cameras"):
                relay.request([int(c) for c in data["live_cameras"]])
        except Exception:
            commands = []
        for cmd in commands:
            try:
                ctx = {"command_id": cmd["id"], "backend_url": backend_url, "headers": headers,
                       "store": (recordings or {}).get("store")}
                result, secret = run_command(cmd["kind"], cmd.get("payload") or {}, locator, context=ctx)
            except Exception as exc:
                result, secret = {"ok": False, "reason_code": "AGENT_ERROR", "fix": f"The CamTrack box hit an error ({type(exc).__name__})."}, None
            body: dict[str, Any] = {"ok": bool(result.get("ok")), "result": result}
            if secret:
                body["rtsp_url"] = secret
            try:
                requests.post(f"{backend_url}/api/edge/commands/{cmd['id']}/result", headers=headers, json=body, timeout=15)
            except Exception as exc:
                logger.warning("Could not report command %s: %s", cmd.get("id"), type(exc).__name__)
        stop.wait(poll_seconds)


def _camera_signature(c: dict[str, Any]) -> str:
    return json.dumps({k: c.get(k) for k in ("rtsp_url", "zones", "analyzer_config", "experimental_analyzers",
                                             "recording_enabled")}, sort_keys=True, default=str)


def keep_system_awake() -> bool:
    """Ask Windows not to idle-sleep while the agent runs (cameras stop being watched when the PC sleeps).
    It cannot stop sleep from closing a laptop lid or pressing the power button."""
    if sys.platform != "win32":
        return False
    import ctypes

    ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
    return bool(ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED))


def run_agent(config_path: str, run_seconds: float | None = None) -> None:
    if keep_system_awake():
        logger.info("Asked Windows not to sleep while the agent runs. Keep the PC plugged in and the lid open.")
    cfg_file = Path(config_path).resolve()
    cfg_dir = cfg_file.parent
    with open(cfg_file, "r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)

    backend_url = cfg["backend_url"].rstrip("/")
    api_key = cfg["api_key"]
    headers = {"X-API-Key": api_key}

    det_cfg = cfg.get("detector") or {}
    if det_cfg.get("type") == "onnx" and det_cfg.get("onnx_model_path"):
        raw_model_path = Path(det_cfg["onnx_model_path"])
        if raw_model_path.is_absolute():
            resolved_model_path = raw_model_path
        else:  # next to the config first, then the agent's own folder (config kept elsewhere, e.g. --config D:/cam/config.yaml)
            options = [cfg_dir / raw_model_path, Path(__file__).resolve().parent / raw_model_path]
            resolved_model_path = next((o for o in options if o.exists()), options[0])
        detector = OnnxDetector(
            model_path=str(resolved_model_path),
            conf_threshold=float(det_cfg.get("confidence_threshold", 0.45)),
            intra_op_threads=int(det_cfg.get("threads", 2)),
        )
    else:
        raise ValueError("Configure an ONNX detector (detector.type: onnx, detector.onnx_model_path)")

    raw_queue_path = Path(cfg.get("queue_db_path", "edge_queue.db"))
    resolved_queue_path = raw_queue_path if raw_queue_path.is_absolute() else (cfg_dir / raw_queue_path)
    queue_db = EventRetryQueue(str(resolved_queue_path), max_queue_mb=float(cfg.get("max_queue_mb", 1024)))
    if queue_db.recovered_unfinished:
        logger.warning("%d event(s) were cut off by the last shutdown; sending them without their clip",
                       queue_db.recovered_unfinished)
    upload_backoff = UploadBackoff()

    stop = threading.Event()
    locator = DeviceLocator()
    revision = ConfigRevision()
    workers: dict[int, CameraWorker] = {}
    relay = LiveRelay(backend_url, headers, workers, fps=float(cfg.get("live_fps", 4.0)))
    relay.start()
    rec_cfg = cfg.get("recording") or {}
    rec_dir = Path(rec_cfg.get("dir", "recordings"))
    recordings: dict[str, Any] = {"store": None, "dir": rec_dir if rec_dir.is_absolute() else cfg_dir / rec_dir}
    # How often the agent asks the server for jobs and live viewers: live view starts within about this long.
    threading.Thread(target=_command_loop, args=(backend_url, headers, locator, stop),
                     kwargs={"poll_seconds": float(cfg.get("command_poll_seconds", 2.0)), "revision": revision,
                             "relay": relay, "recordings": recordings}, daemon=True).start()

    def recording_store(policy: dict[str, Any]) -> RecordingStore:
        """Created the first time a camera has recording on; the shop's retention comes from the server."""
        store = recordings["store"]
        retention = float(policy.get("retention_days") or rec_cfg.get("retention_days", 7))
        max_gb = float(policy.get("max_gb") or rec_cfg.get("max_gb", 50))
        if store is None:
            store = RecordingStore(recordings["dir"], retention_days=retention, max_gb=max_gb,
                                   min_free_gb=float(rec_cfg.get("min_free_gb", 5)))
            recovered = store.recover_parts()
            if recovered:
                logger.warning("%d recording segment(s) were cut off by the last shutdown; kept what was written", recovered)
            recordings["store"] = store
        else:
            store.retention = timedelta(days=max(0.01, retention))
            store.max_bytes = int(max_gb * 1024 ** 3)
        return store

    def on_relocated(camera_id: int, new_ip: str, identity: dict[str, Any]) -> None:
        try:
            requests.post(f"{backend_url}/api/edge/cameras/{camera_id}/relocate", headers=headers,
                          json={"new_ip": new_ip, **identity}, timeout=10)
        except Exception as exc:
            logger.warning("Could not report new IP for cam %s: %s", camera_id, type(exc).__name__)

    signatures: dict[int, str] = {}

    def sync_cameras() -> None:
        try:
            resp = requests.get(f"{backend_url}/api/edge/config", headers=headers, timeout=10)
            resp.raise_for_status()
        except Exception as exc:
            logger.warning("Config refresh failed (keeping current cameras): %s", type(exc).__name__)
            return
        data = resp.json()
        revision.note_loaded(data.get("config_rev"))
        wanted = {int(c["id"]): c for c in data.get("cameras", [])}
        policy = data.get("recording_policy") or {}
        for cam_id in list(workers):
            if cam_id not in wanted or _camera_signature(wanted[cam_id]) != signatures[cam_id]:
                # Relocations update the URL locally first; skip restart when only the host we already use changed.
                if cam_id in wanted and _camera_signature(wanted[cam_id]) == _camera_signature(workers[cam_id].cam_cfg):
                    signatures[cam_id] = _camera_signature(wanted[cam_id])
                    continue
                workers.pop(cam_id).stop()
                signatures.pop(cam_id, None)
                logger.info("Cam %s removed or changed; restarting worker", cam_id)
        for cam_id, c in wanted.items():
            if cam_id in workers:
                continue
            recorder = None
            if c.get("recording_enabled"):
                recorder = CameraRecorder(recording_store(policy), cam_id, fps=float(rec_cfg.get("fps", 5.0)),
                                          segment_seconds=float(rec_cfg.get("segment_seconds", 60)),
                                          max_width=int(rec_cfg.get("max_width", 960)))
            w = CameraWorker(cam_cfg=dict(c), detector=detector, queue_db=queue_db,
                             sample_fps=float(cfg.get("sample_fps", 5.0)),
                             cooldown_seconds=float(cfg.get("cooldown_seconds", 30.0)), recorder=recorder,
                             test_event_seconds=float(cfg.get("test_events_every_seconds", 0) or 0))
            w.locator, w.on_relocated = locator, on_relocated
            workers[cam_id] = w
            signatures[cam_id] = _camera_signature(c)
            w.start()
        blur = bool(data.get("privacy_blur", True))
        # Plates are read only when the owner turned plate reading on AND a reader is installed (none ships yet).
        reader = load_reader() if data.get("plate_reading") else None
        for w in list(workers.values()):
            w.privacy_blur = blur
            w.plate_reader = reader
            if getattr(w, "analyzer_pipeline", None) is not None:
                w.analyzer_pipeline.plate_reader = reader

    sync_cameras()
    hb_interval = float(cfg.get("heartbeat_interval_seconds", 30))
    refresh_interval = float(cfg.get("config_refresh_seconds", 60))
    last_hb = 0.0
    last_reported: Optional[dict[int, str]] = None
    clock: Optional[dict[str, float]] = None  # last heartbeat round-trip clock measurement
    last_refresh = time.time()
    started = time.time()
    last_rec_report = 0.0
    last_enforce = time.time()

    while run_seconds is None or time.time() - started < run_seconds:
        upload_pending(queue_db, backend_url, headers, backoff=upload_backoff)

        since_refresh = time.time() - last_refresh
        if since_refresh >= refresh_interval or (revision.changed.is_set() and since_refresh >= 3.0):
            revision.changed.clear()
            sync_cameras()
            last_refresh = time.time()

        statuses = {w.camera_id: w.reported_status() for w in list(workers.values())}
        if _heartbeat_due(statuses, last_reported, last_hb, time.time(), hb_interval):
            try:
                rec_store = recordings["store"]
                rec_report = None
                if rec_store is not None and time.time() - last_rec_report >= float(rec_cfg.get("report_seconds", 120)):
                    rec_cams = [w.camera_id for w in list(workers.values()) if w.recorder is not None]
                    rec_report = rec_store.report(rec_cams)
                    for w in list(workers.values()):
                        if w.recorder is not None and str(w.camera_id) in rec_report:
                            rec_report[str(w.camera_id)]["status"] = w.recorder.status
                    last_rec_report = time.time()
                hb_payload = {
                    "agent_version": AGENT_VERSION,
                    "agent_time": datetime.now(timezone.utc).isoformat(),
                    **({"clock_offset_s": clock["offset"], "clock_rtt_s": clock["rtt"]} if clock else {}),
                    "delivery": queue_db.stats(),
                    **({"recordings": rec_report} if rec_report is not None else {}),
                    "cameras": [
                        {
                            "camera_id": w.camera_id,
                            "status": statuses.get(w.camera_id, w.reported_status()),
                            "fps": w.measured_fps,
                            "stream_fps": w.stream_fps,
                            "error_count": w.error_count,
                            "reconnects": w.reconnects,
                            "stalls": w.stalls,
                            "resolution": w.resolution,
                            "health_state": w.health_report.get("state"),
                            "health_metrics": w.health_report.get("metrics"),
                        }
                        for w in list(workers.values())
                    ],
                }
                sent = time.time()
                resp = requests.post(f"{backend_url}/api/edge/heartbeat", headers=headers, json=hb_payload, timeout=5)
                got = time.time()
                if resp.ok:
                    sample = clock_sample(resp.json(), sent, got)
                    if sample is not None and sample["rtt"] <= 2.0:
                        clock = sample  # sent with the next heartbeat; slow round trips are not precise enough
                last_hb = time.time()
                last_reported = statuses
            except Exception as exc:
                logger.warning("Heartbeat failed: %s", type(exc).__name__)

        if recordings["store"] is not None and time.time() - last_enforce >= 600:
            recordings["store"].enforce()  # retention and disk space
            last_enforce = time.time()

        time.sleep(2.0)
    stop.set()
    relay.stop_event.set()
    for w in workers.values():
        w.stop()


DEFAULT_CONFIG: dict[str, Any] = {
    "agent_name": "Shop Edge Box",
    "detector": {"type": "onnx", "onnx_model_path": "models/yolox_nano.onnx", "confidence_threshold": 0.45},
    "sample_fps": 5.0,
    "cooldown_seconds": 30.0,
    "heartbeat_interval_seconds": 30,
    "config_refresh_seconds": 60,
    "queue_db_path": "edge_queue.db",
}


def pair_with_code(code: str, config_path: str, backend_url: str = "http://127.0.0.1:5050", server: str | None = None) -> dict[str, Any]:
    """Exchange a 6-char pairing code at /api/edge/pair and save api_key to config.yaml."""
    cfg_file = Path(config_path).resolve()
    cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    target_backend = (server or cfg.get("backend_url") or backend_url).rstrip("/")
    # The key this PC already has keeps it the same box, with its cameras. Only the server that issued it may see it.
    known = cfg.get("api_key") if (cfg.get("backend_url") or "").rstrip("/") == target_backend else None
    resp = requests.post(
        f"{target_backend}/api/edge/pair",
        json={"code": code.strip().upper(), "agent_name": cfg.get("agent_name", "Edge Box")},
        headers={"X-API-Key": known} if known else {},
        timeout=10,
    )
    if not resp.ok:
        try:
            err_msg = resp.json().get("error") or resp.text
        except Exception:
            err_msg = resp.text
        raise SystemExit(f"Pairing failed: {err_msg}")
    paired = resp.json()
    cfg["backend_url"] = target_backend
    cfg["api_key"] = paired["api_key"]
    cfg_file.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    logger.info("Paired edge agent #%s and updated %s", paired["agent_id"], cfg_file)
    return {"paired": paired}


def scan_qr_and_pair(source: str, config_path: str, backend_url: str = "http://127.0.0.1:5050") -> dict[str, Any]:
    """Read a CamTrack pairing or RTSP QR code from a camera/webcam frame and pair automatically."""
    from edge_core.qr_onboarding import decode_qr_from_frame, parse_qr_payload

    src: int | str = int(source) if source.isdigit() else source
    cap = cv2.VideoCapture(src)
    decoded_text = None
    try:
        if not cap.isOpened():
            raise RuntimeError(
                f"Could not open camera/stream '{source}'. If this PC has no webcam, use --pair <6-CHAR-CODE> instead."
            )
        for _ in range(30):
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            decoded_text = decode_qr_from_frame(frame)
            if decoded_text:
                break
            time.sleep(0.2)
    finally:
        cap.release()

    if not decoded_text:
        raise RuntimeError(f"No QR code detected from source '{source}'.")

    parsed = parse_qr_payload(decoded_text)
    if parsed.get("kind") != "pairing" or not parsed.get("code"):
        return {"decoded": True, "parsed": parsed}

    res = pair_with_code(parsed["code"], config_path, backend_url=backend_url)
    return {"decoded": True, **res}


def main() -> None:
    import getpass

    default_cfg = str(Path(__file__).resolve().parent / "config.yaml")
    parser = argparse.ArgumentParser(description="CamTrack Edge Agent")
    parser.add_argument("--config", default=default_cfg, help="Path to config.yaml")
    parser.add_argument("--server", default=None, help="Your CamTrack server address, e.g. https://<your-server>")
    parser.add_argument("--pair", default=None, help="6-character pairing code shown in CamTrack; the agent then keeps running")
    parser.add_argument("--pair-only", action="store_true", help="Pair and exit")
    parser.add_argument("--scan-qr", default=None, help="Webcam index (0) or RTSP URL to scan a pairing QR code")
    parser.add_argument("--discover", action="store_true", help="List cameras on this network and exit")
    parser.add_argument("--probe", default=None, metavar="IP", help="Find the stream of one camera (asks for its password) and exit")
    parser.add_argument("--user", default="", help="Camera username for --probe")
    parser.add_argument("--brand", default=None, help="Optional brand for --probe: hikvision, dahua, tplink, axis, reolink, ...")
    parser.add_argument("--channel", type=int, default=1, help="DVR/NVR channel for --probe (Camera 05 = 5)")
    parser.add_argument("--network", default=None, help="Network for --discover, e.g. 192.168.0.0/24 (default: this PC's /24)")
    parser.add_argument("--stream", default="main", choices=["main", "sub"], help="main = full quality, sub = lighter stream")
    parser.add_argument("--onvif-port", type=int, default=None, help="Ask the camera for its stream over ONVIF on this port (Tapo: 2020)")
    args = parser.parse_args()
    if args.discover:
        print(json.dumps(discover_devices(network=args.network), indent=2))
    elif args.probe:
        pw = getpass.getpass(f"Password for {args.user or '(none)'}@{args.probe} (Enter for none): ") if args.user else ""
        xaddrs = [f"http://{args.probe}:{args.onvif_port}/onvif/device_service"] if args.onvif_port else None
        res = probe_camera(args.probe, args.user, pw, brand=args.brand, stream=args.stream, onvif_xaddrs=xaddrs,
                           channel=args.channel)
        res.pop("rtsp_url", None)
        if res.get("verification"):
            res["verification"].pop("thumbnail_b64", None)
        print(json.dumps(res, indent=2))
    elif args.pair is not None:
        print(json.dumps(pair_with_code(args.pair, args.config, server=args.server), indent=2))
        if not args.pair_only:
            run_agent(args.config)
    elif args.scan_qr is not None:
        print(json.dumps(scan_qr_and_pair(args.scan_qr, args.config), indent=2))
    else:
        run_agent(args.config)


if __name__ == "__main__":
    main()
