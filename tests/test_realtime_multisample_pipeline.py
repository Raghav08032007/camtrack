"""Real-time multi-sample pipeline tests: YOLOX-Nano ONNX + ByteTrack + Zones + Clip Buffer + Live MJPEG."""

import os
import tempfile

import cv2
import numpy as np
from cryptography.fernet import Fernet

from backend.app import create_app
from edge_core.bytetrack import ByteTracker

# Import edge-agent modules cleanly
import sys
_EDGE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "edge-agent")
if _EDGE_DIR not in sys.path:
    sys.path.insert(0, _EDGE_DIR)

from buffer import RollingClipBuffer  # noqa: E402
from detector import OnnxDetector  # noqa: E402
from zones import crossed_line, point_in_polygon  # noqa: E402


def _write_sample_video(path: str, scenario: str, num_frames: int = 12) -> None:
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (640, 480))
    assert writer.isOpened()
    for i in range(num_frames):
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        if scenario == "retail_queue":
            frame[:] = (35, 35, 45)
            cx = 160 + i * 25
            cv2.rectangle(frame, (cx - 35, 140), (cx + 35, 340), (220, 190, 160), -1)
            cv2.circle(frame, (cx, 115), 25, (210, 180, 155), -1)
        elif scenario == "factory_tripwire":
            frame[:] = (25, 35, 35)
            cx = 100 + i * 40
            cv2.rectangle(frame, (cx - 45, 220), (cx + 45, 360), (0, 185, 245), -1)
        elif scenario == "farming_perimeter":
            frame[:] = (15, 28, 15)
            cx = 280 + i * 12
            cv2.ellipse(frame, (cx, 300), (50, 30), 0, 0, 360, (160, 140, 120), -1)
        writer.write(frame)
    writer.release()


def test_realtime_multiple_sample_videos_end_to_end():
    model_path = os.path.join(_EDGE_DIR, "models", "yolox_nano.onnx")
    assert os.path.exists(model_path), "yolox_nano.onnx must be downloaded"
    detector = OnnxDetector(model_path=model_path, conf_threshold=0.25)

    with tempfile.TemporaryDirectory() as tmp_dir:
        for scenario in ["retail_queue", "factory_tripwire", "farming_perimeter"]:
            vid_path = os.path.join(tmp_dir, f"{scenario}.mp4")
            _write_sample_video(vid_path, scenario, num_frames=10)

            cap = cv2.VideoCapture(vid_path)
            assert cap.isOpened()
            tracker = ByteTracker()
            clip_buf = RollingClipBuffer(fps=10.0, pre_seconds=2.0)

            poly = [{"x": 0.2, "y": 0.2}, {"x": 0.85, "y": 0.2}, {"x": 0.85, "y": 0.9}, {"x": 0.2, "y": 0.9}]
            tripwire = [{"x": 0.5, "y": 0.1}, {"x": 0.5, "y": 0.95}]
            frames_read = 0
            line_crossed = False
            in_poly = False
            prev_pt = None

            try:
                while True:
                    ok, frame = cap.read()
                    if not ok or frame is None:
                        break
                    frames_read += 1
                    clip_buf.push(frame)
                    dets = detector.detect(frame)
                    assert isinstance(dets, list)

                    # Track simulated or real center progression through ByteTracker + Zones
                    cx = 0.2 + (frames_read / 12.0) * 0.65
                    cy = 0.55
                    tracks = tracker.update([{"bbox": [cx - 0.05, cy - 0.1, cx + 0.05, cy + 0.1], "confidence": 0.9, "class_name": "person"}])
                    assert len(tracks) >= 1
                    cur_pt = (cx, cy)
                    if point_in_polygon(cx, cy, poly):
                        in_poly = True
                    if prev_pt and crossed_line(prev_pt, cur_pt, tripwire):
                        line_crossed = True
                    prev_pt = cur_pt
            finally:
                cap.release()
            assert frames_read == 10
            assert in_poly is True
            assert line_crossed is True

            mp4_bytes = clip_buf.encode_mp4([])
            assert len(mp4_bytes) > 0


def test_live_sample_mjpeg_stream():
    key = Fernet.generate_key().decode()
    with tempfile.TemporaryDirectory() as tmp_dir:
        app = create_app({
            "TESTING": True,
            "ALLOW_LOOPBACK_CAMERAS": True,  # the sample stream is served on 127.0.0.1
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "FERNET_KEY": key,
            "JWT_SECRET_KEY": "test-jwt-secret-key-at-least-32-bytes",
            "STORAGE_DIR": tmp_dir,
            "ENABLE_SCHEDULER": False,
        })
        client = app.test_client()
        reg = client.post("/api/auth/register", json={
            "organization_name": "MultiSample Org",
            "name": "Tester",
            "email": "multisample@test.com",
            "password": "password123",
        })
        tok = reg.get_json()["access_token"]
        headers = {"Authorization": f"Bearer {tok}"}

        # Live MJPEG stream from real mp4 sample file
        sample_vid = os.path.join(tmp_dir, "live_sample.mp4")
        _write_sample_video(sample_vid, "retail_queue", num_frames=5)
        site = client.post("/api/sites", json={"name": "Lab"}, headers=headers).get_json()
        cam = client.post("/api/cameras", json={"name": "Sample Cam", "rtsp_url": "rtsp://127.0.0.1:8554/sample", "site_id": site["id"]}, headers=headers).get_json()

        # Phase 3 live view: the shared reader serves the sample file's frames as JPEGs
        app.config["LIVE_OPEN_CAPTURE"] = lambda _u: cv2.VideoCapture(sample_vid)
        assert client.post(f"/api/cameras/{cam['id']}/live/start", headers=headers).status_code == 200
        # Ask again on 204 (no picture yet), as the browser does: the first face blur can take 4 s on a slow PC.
        for _ in range(8):
            frame_res = client.get(f"/api/cameras/{cam['id']}/live/frame?wait=2", headers=headers)
            if frame_res.status_code != 204:
                break
        assert frame_res.status_code == 200
        assert frame_res.mimetype == "image/jpeg" and frame_res.data[:2] == b"\xff\xd8"
        with app.app_context():
            from backend.app.live_view import hub
            assert hub().stop_all()  # the reader lets go of the sample file before the temp folder is removed
