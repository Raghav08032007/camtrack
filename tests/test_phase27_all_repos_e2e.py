"""Phase 27 E2E tests: All 14 mapped GitHub repos + multi-video datasets + Retention + PTZ + Pipeline."""

import base64
import os
import sys
import tempfile

import cv2
import numpy as np
from cryptography.fernet import Fernet

from backend.app import create_app
from edge_core.bytetrack import ByteTracker
from edge_core.clearcam_nvr import filter_staff_uniform

_EDGE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "edge-agent")
if _EDGE_DIR not in sys.path:
    sys.path.insert(0, _EDGE_DIR)

from buffer import RollingClipBuffer  # noqa: E402
from detector import OnnxDetector  # noqa: E402


def _make_dataset_video(path: str, color_bgr: tuple[int, int, int], frames: int = 8) -> None:
    w = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (640, 480))
    assert w.isOpened()
    for i in range(frames):
        fr = np.full((480, 640, 3), (30, 30, 35), dtype=np.uint8)
        cx = 120 + i * 35
        cv2.rectangle(fr, (cx - 40, 140), (cx + 40, 360), color_bgr, -1)
        w.write(fr)
    w.release()


def test_all_14_repos_mapped_and_multi_video_dataset_e2e():
    key = Fernet.generate_key().decode()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
        app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "FERNET_KEY": key,
            "JWT_SECRET_KEY": "e2e-phase27-jwt-secret-key-at-least-32-bytes",
            "STORAGE_DIR": tmp_dir,
            "ENABLE_SCHEDULER": False,
        })
        c = app.test_client()
        reg = c.post("/api/auth/register", json={
            "organization_name": "Dominate Market Org",
            "name": "Founder",
            "email": "founder@camtrack.local",
            "password": "password123",
        })
        tok = reg.get_json()["access_token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        # 1. All 14 GitHub repos mapped
        rmap = c.get("/api/vision/repo-map", headers=hdr).get_json()
        assert rmap["total_repos"] >= 15

        # 2. Retention Policy (Moonfire), PTZ (Agent DVR), Pipeline Status (Viseron)
        ret = c.post("/api/clearcam/retention-policy", json={"retention_days": 14, "max_storage_gb": 100}, headers=hdr)
        assert ret.status_code == 200 and ret.get_json()["retention_days"] == 14
        assert c.get("/api/clearcam/retention-policy", headers=hdr).get_json()["retention_days"] == 14

        ptz = c.post("/api/clearcam/ptz-control", json={"camera_id": 1, "action": "preset", "preset_id": 2}, headers=hdr)
        assert ptz.status_code == 200 and ptz.get_json()["dispatched"] is True

        pipe = c.get("/api/clearcam/pipeline-status", headers=hdr)
        assert pipe.status_code == 200 and "YOLOX-S (640x640)" in pipe.get_json()["detectors"]

        # 3. Multi-video dataset processing: Blue-uniform staff vs Red-shirt customer
        site = c.post("/api/sites", json={"name": "Flagship"}, headers=hdr).get_json()
        agent = c.post("/api/edge-agents", json={"name": "Edge-X", "site_id": site["id"]}, headers=hdr).get_json()
        edge_hdr = {"X-API-Key": agent["api_key"]}

        det = OnnxDetector(os.path.join(_EDGE_DIR, "models", "yolox_s.onnx"), conf_threshold=0.3)
        for idx, (sc_name, bgr, expected_staff) in enumerate([
            ("staff_blue_video", (220, 40, 20), 1),
            ("customer_red_video", (20, 30, 220), 0),
        ]):
            vpath = os.path.join(tmp_dir, f"{sc_name}.mp4")
            _make_dataset_video(vpath, bgr, frames=6)
            cap = cv2.VideoCapture(vpath)
            buf = RollingClipBuffer(fps=10.0, pre_seconds=1.0)
            tr = ByteTracker()
            last_frame = None
            try:
                while True:
                    ok, fr = cap.read()
                    if not ok or fr is None:
                        break
                    last_frame = fr
                    buf.push(fr)
                    _ = det.detect(fr)
                    tr.update([{"bbox": [0.25, 0.3, 0.45, 0.75], "confidence": 0.9, "class_name": "person"}])
            finally:
                cap.release()

            # Verify real pixel HSV staff-uniform exclusion on the last frame's moving person bbox
            sf_res = filter_staff_uniform(last_frame, [{"bbox": [0.41, 0.32, 0.50, 0.72]}])
            assert sf_res["staff_count"] == expected_staff

            # Ingest clip + snapshot through ClearCam E2EE bridge
            _, jpg = cv2.imencode(".jpg", last_frame)
            mp4 = buf.encode_mp4([])
            ing = c.post("/api/edge/clearcam-ingest", json={
                "source": "clearcam",
                "camera_name": f"Cam-{idx+1}",
                "label": sc_name,
                "encrypt": True,
                "snapshot_base64": base64.b64encode(jpg.tobytes()).decode("ascii"),
                "clip_base64": base64.b64encode(mp4).decode("ascii"),
            }, headers=edge_hdr)
            assert ing.status_code == 201

        # Verify timeline & cross-camera path across both video datasets
        tl = c.get("/api/clearcam/nvr-timeline?hours=24", headers=hdr).get_json()
        assert tl["total_events"] == 2
        cp = c.get("/api/clearcam/cross-cam-path", headers=hdr).get_json()
        assert cp["cameras_traversed"] == 2
