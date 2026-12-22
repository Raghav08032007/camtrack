"""Standalone CamTrack Edge Agent: RTSP capture, motion filter, detector, zones, 15s clip & retry queue."""

import argparse
import json
import logging
import os
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import cv2
import requests
import yaml

from analyzers import AnalyzerPipeline
from buffer import PostEventClipRecorder, RollingClipBuffer
from detector import OnnxDetector
from queue_db import EventRetryQueue
from tracker import ByteTracker
from zones import crossed_line, is_within_schedule, point_in_polygon

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("edge-agent")


class CameraWorker(threading.Thread):
    def __init__(
        self,
        cam_cfg: dict[str, Any],
        detector: Any,
        queue_db: EventRetryQueue,
        sample_fps: float = 5.0,
        cooldown_seconds: float = 30.0,
    ) -> None:
        super().__init__(daemon=True)
        self.cam_cfg = cam_cfg
        self.detector = detector
        self.queue_db = queue_db
        self.sample_fps = sample_fps
        self.cooldown_seconds = cooldown_seconds

        self.camera_id: int = int(cam_cfg["id"])
        self.zones: list[dict[str, Any]] = cam_cfg.get("zones") or []
        self.frame_skip: int = max(1, int(cam_cfg.get("frame_skip", 1)))
        self._frame_idx: int = 0
        self.bg_sub = cv2.createBackgroundSubtractorMOG2(history=200, varThreshold=32, detectShadows=False)
        self.tracker = ByteTracker()
        self.buffer = RollingClipBuffer(fps=sample_fps, pre_seconds=5.0)
        self.post_recorder = PostEventClipRecorder(
            fps=sample_fps,
            post_seconds=float(cam_cfg.get("post_event_seconds", 10.0)),
            on_ready=self._enqueue_recorded_clip,
        )
        self.analyzer_pipeline = AnalyzerPipeline(
            site_config=cam_cfg.get("analyzer_config"),
            enable_experimental=cam_cfg.get("experimental_analyzers"),
            cooldown_seconds=cooldown_seconds,
        )
        self.last_alert_ts: dict[int, float] = {}

        self.status = "offline"
        self.measured_fps = 0.0
        self.error_count = 0
        self.resolution = ""
        self._stop_event = threading.Event()

    def _normalized_url(self) -> str:
        url = self.cam_cfg["rtsp_url"]
        parsed = urlparse(url)
        if parsed.hostname and parsed.hostname.lower() == "localhost":
            url = url.replace("://localhost", "://127.0.0.1", 1).replace("@localhost", "@127.0.0.1", 1)
        return url

    def run(self) -> None:
        backoff = 1.0
        interval = 1.0 / max(1.0, self.sample_fps)

        while not self._stop_event.is_set():
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp|stimeout;8000000"
            cap = cv2.VideoCapture(self._normalized_url(), cv2.CAP_FFMPEG)
            if not cap.isOpened():
                self.status = "offline"
                self.error_count += 1
                logger.warning("Cam %s unreachable; retrying in %.1fs", self.camera_id, backoff)
                time.sleep(backoff)
                backoff = min(30.0, backoff * 2)
                continue

            backoff = 1.0
            self.status = "online"
            self.tracker = ByteTracker()
            self.analyzer_pipeline = AnalyzerPipeline(site_config=self.cam_cfg.get("analyzer_config"), enable_experimental=self.cam_cfg.get("experimental_analyzers"), cooldown_seconds=self.cooldown_seconds)
            logger.info("Cam %s connected", self.camera_id)

            while not self._stop_event.is_set():
                t0 = time.time()
                ret, frame = cap.read()
                if not ret or frame is None:
                    self.status = "offline"
                    self.error_count += 1
                    break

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
                        self._emit_analyzer_events(cap, frame, tracked, emitted)

                elapsed = time.time() - t0
                if elapsed < interval:
                    time.sleep(interval - elapsed)
                self.measured_fps = round(1.0 / max(0.01, time.time() - t0), 1)

            self.post_recorder.flush(wait=False)
            cap.release()

    def _check_zones(self, cap: cv2.VideoCapture, trigger_frame: Any, tracked: list[dict]) -> None:
        now = time.time()
        for zone in self.zones:
            zid = int(zone["id"])
            if now - self.last_alert_ts.get(zid, 0.0) < self.cooldown_seconds:
                continue
            if not is_within_schedule(zone.get("schedule_json") or {}):
                continue

            poly = zone.get("polygon_json") or []
            ztype = zone.get("type", "intrusion")
            triggered = False
            for det in tracked:
                if det["label"] not in ("person", "car", "truck"):
                    continue
                cx, cy = det["centroid"]
                if ztype in ("intrusion", "count") and point_in_polygon(cx, cy, poly):
                    triggered = True
                    break
                if ztype == "line" and crossed_line(det["prev_centroid"], (cx, cy), poly):
                    triggered = True
                    break

            if not triggered:
                continue

            self.last_alert_ts[zid] = now
            snap_bytes = self.buffer.snapshot_with_bboxes(trigger_frame, tracked)

            # Capture up to 10s post-event frames (at sample_fps)
            post_frames = []
            post_count = int(self.sample_fps * 10)
            for _ in range(post_count):
                if self._stop_event.is_set():
                    break
                r, fr = cap.read()
                if not r or fr is None:
                    break
                post_frames.append(fr)
                time.sleep(1.0 / max(1.0, self.sample_fps))

            clip_bytes = self.buffer.encode_mp4(post_frames)
            payload = {
                "camera_id": self.camera_id,
                "type": ztype,
                "severity": "high" if ztype == "intrusion" else "medium",
                "meta_json": {
                    "zone_id": zid,
                    "zone_name": zone.get("name"),
                    "detections": len(tracked),
                },
            }
            self.queue_db.enqueue(payload, snap_bytes, clip_bytes)
            logger.info("Cam %s queued %s event for zone '%s'", self.camera_id, ztype, zone.get("name"))

    def _enqueue_recorded_clip(self, payload: dict[str, Any], snap_bytes: bytes, clip_bytes: bytes) -> None:
        self.queue_db.enqueue(payload, snap_bytes, clip_bytes)
        logger.info("Cam %s queued %s event with full pre+post clip (%d bytes)", self.camera_id, payload.get("type"), len(clip_bytes))

    def _emit_analyzer_events(
        self, cap: cv2.VideoCapture, trigger_frame: Any, tracked: list[dict], events: list[dict[str, Any]]
    ) -> None:
        # Non-blocking: service flow is metadata-only (immediate enqueue);
        # media alerts schedule 10s post-event capture without pausing live tracking.
        media_events = [ev for ev in events if ev["event_type"] not in {"service_observation", "service_journey"}]
        snap_bytes = self.buffer.snapshot_with_bboxes(trigger_frame, tracked) if media_events else b""
        pre_frames = list(self.buffer.frames) if media_events else []
        observed_at = datetime.now(timezone.utc).isoformat()
        for ev in events:
            flow = ev["event_type"] in {"service_observation", "service_journey"}
            payload = {
                "camera_id": self.camera_id, "source_uid": str(uuid.uuid4()), "occurred_at": observed_at,
                "type": ev["event_type"], "severity": ev["severity"],
                "meta_json": {"label": ev["label"], "confidence": ev["confidence"], "zone_id": ev.get("zone_id"),
                              **(ev.get("meta") or {}), "source": "edge_onnx",
                              **({"schema": "service_flow_v1"} if flow else {})},
            }
            if flow:
                self.queue_db.enqueue(payload, b"", b"")
            else:
                self.post_recorder.schedule(payload, snap_bytes, pre_frames)


def run_agent(config_path: str) -> None:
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
        resolved_model_path = raw_model_path if raw_model_path.is_absolute() else (cfg_dir / raw_model_path)
        detector = OnnxDetector(
            model_path=str(resolved_model_path),
            conf_threshold=float(det_cfg.get("confidence_threshold", 0.45)),
        )
    else:
        raise ValueError("Configure an ONNX detector (detector.type: onnx, detector.onnx_model_path)")

    raw_queue_path = Path(cfg.get("queue_db_path", "edge_queue.db"))
    resolved_queue_path = raw_queue_path if raw_queue_path.is_absolute() else (cfg_dir / raw_queue_path)
    queue_db = EventRetryQueue(str(resolved_queue_path))

    resp = requests.get(f"{backend_url}/api/edge/config", headers=headers, timeout=10)
    resp.raise_for_status()
    cam_list = resp.json().get("cameras", [])

    workers = [
        CameraWorker(
            cam_cfg=c,
            detector=detector,
            queue_db=queue_db,
            sample_fps=float(cfg.get("sample_fps", 5.0)),
            cooldown_seconds=float(cfg.get("cooldown_seconds", 30.0)),
        )
        for c in cam_list
    ]
    for w in workers:
        w.start()

    hb_interval = float(cfg.get("heartbeat_interval_seconds", 30))
    last_hb = 0.0

    while True:
        # Flush retry queue
        for row_id, payload, snap_bytes, clip_bytes in queue_db.peek_all():
            try:
                files = {}
                if snap_bytes:
                    files["snapshot"] = ("snapshot.jpg", snap_bytes, "image/jpeg")
                if clip_bytes:
                    files["clip"] = ("clip.mp4", clip_bytes, "video/mp4")
                r = requests.post(
                    f"{backend_url}/api/edge/events",
                    headers=headers,
                    data={"payload": json.dumps(payload)},
                    files=files,
                    timeout=15,
                )
                if r.status_code in (200, 201):
                    queue_db.delete(row_id)
            except Exception as exc:
                logger.warning("Upload retry pending (row=%s): %s", row_id, exc)
                break

        # Send 30s heartbeat
        if time.time() - last_hb >= hb_interval:
            try:
                hb_payload = {
                    "cameras": [
                        {
                            "camera_id": w.camera_id,
                            "status": w.status,
                            "fps": w.measured_fps,
                            "error_count": w.error_count,
                            "resolution": w.resolution,
                        }
                        for w in workers
                    ]
                }
                requests.post(f"{backend_url}/api/edge/heartbeat", headers=headers, json=hb_payload, timeout=5)
                last_hb = time.time()
            except Exception as exc:
                logger.warning("Heartbeat failed: %s", exc)

        time.sleep(2.0)


def pair_with_code(code: str, config_path: str, backend_url: str = "http://127.0.0.1:5050") -> dict[str, Any]:
    """Exchange a 6-char pairing code at /api/edge/pair and save api_key to config.yaml."""
    cfg_file = Path(config_path).resolve()
    cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    target_backend = (cfg.get("backend_url") or backend_url).rstrip("/")
    resp = requests.post(
        f"{target_backend}/api/edge/pair",
        json={"code": code.strip().upper(), "agent_name": cfg.get("agent_name", "Edge Box")},
        timeout=10,
    )
    if not resp.ok:
        try:
            err_msg = resp.json().get("error") or resp.text
        except Exception:
            err_msg = resp.text
        raise SystemExit(f"Pairing failed ({resp.status_code}): {err_msg}")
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


if __name__ == "__main__":
    default_cfg = str(Path(__file__).resolve().parent / "config.yaml")
    parser = argparse.ArgumentParser(description="CamTrack Edge Agent")
    parser.add_argument("--config", default=default_cfg, help="Path to config.yaml")
    parser.add_argument("--pair", default=None, help="6-character pairing code from Add Camera Wizard")
    parser.add_argument("--scan-qr", default=None, help="Webcam index (0) or RTSP URL to scan a pairing QR code")
    args = parser.parse_args()
    if args.pair is not None:
        print(json.dumps(pair_with_code(args.pair, args.config), indent=2))
    elif args.scan_qr is not None:
        print(json.dumps(scan_qr_and_pair(args.scan_qr, args.config), indent=2))
    else:
        run_agent(args.config)
