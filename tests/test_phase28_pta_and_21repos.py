"""Phase 28 tests: 21 GitHub repos + People/Things/Actions + Requirement-Matched Owner Reports on multi-video datasets."""

import os
import sys
import tempfile

import cv2
import numpy as np
from cryptography.fernet import Fernet

from backend.app import create_app
from edge_core.bytetrack import ByteTracker
from edge_core.pta_analyzer import analyze_people_things_actions, build_owner_requirement_report

_EDGE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "edge-agent")
if _EDGE_DIR not in sys.path:
    sys.path.insert(0, _EDGE_DIR)

from detector import OnnxDetector  # noqa: E402


def _make_scenario_video(path: str, mode: str, frames: int = 6) -> None:
    w = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (640, 480))
    assert w.isOpened()
    for i in range(frames):
        fr = np.full((480, 640, 3), (35, 35, 40), dtype=np.uint8)
        if mode == "factory_spill_fall":
            # Bright orange/yellow spill on lower floor (y > 60%) triggers Anomalib-style floor anomaly
            cv2.rectangle(fr, (100, 310), (540, 460), (0, 200, 255), -1)
        elif mode == "retail_cash_counter":
            cv2.rectangle(fr, (200 + i * 10, 160), (280 + i * 10, 320), (200, 170, 140), -1)
        elif mode == "gate_truck_ocr":
            cv2.rectangle(fr, (150 + i * 15, 180), (350 + i * 15, 340), (180, 180, 180), -1)
        w.write(fr)
    w.release()


def test_21_repos_and_people_things_actions_multi_video_datasets():
    key = Fernet.generate_key().decode()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
        app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "FERNET_KEY": key,
            "JWT_SECRET_KEY": "pta-phase28-jwt-secret-key-at-least-32-bytes",
            "STORAGE_DIR": tmp_dir,
            "ENABLE_SCHEDULER": False,
        })
        c = app.test_client()
        reg = c.post("/api/auth/register", json={
            "organization_name": "PTA Enterprise",
            "name": "Owner",
            "email": "pta@camtrack.local",
            "password": "password123",
        })
        hdr = {"Authorization": f"Bearer {reg.get_json()['access_token']}"}

        # 1. Verify all 21 GitHub repos mapped
        rmap = c.get("/api/vision/repo-map", headers=hdr).get_json()
        assert rmap["total_repos"] == 21

        det = OnnxDetector(os.path.join(_EDGE_DIR, "models", "yolox_s.onnx"), conf_threshold=0.3)

        scenarios = [
            ("retail_cash_counter", "retail", "Check cashier hand reach and items at counter",
             [{"label": "person", "confidence": 0.92, "bbox": [0.3, 0.2, 0.45, 0.7]},
              {"label": "box", "confidence": 0.85, "bbox": [0.5, 0.5, 0.6, 0.7]}],
             ["hand_reach_cash_drawer"], "", False),
            ("factory_spill_fall", "industrial", "Detect floor chemical spill and worker safety",
             [{"label": "person", "confidence": 0.91, "bbox": [0.2, 0.2, 0.35, 0.65]}],
             ["worker_in_zone"], "", True),
            ("gate_truck_ocr", "farming", "Log mandi truck plate and crate dispatch",
             [{"label": "person", "confidence": 0.88, "bbox": [0.15, 0.3, 0.25, 0.7]},
              {"label": "truck", "confidence": 0.95, "bbox": [0.3, 0.3, 0.7, 0.75]}],
             ["vehicle_entry"], "TN38AB1234", False),
        ]

        for mode, biz, req_text, sim_dets, sim_acts, ocr, expect_anomaly in scenarios:
            vpath = os.path.join(tmp_dir, f"{mode}.mp4")
            _make_scenario_video(vpath, mode, frames=5)
            cap = cv2.VideoCapture(vpath)
            tr = ByteTracker()
            last_frame = None
            try:
                while True:
                    ok, fr = cap.read()
                    if not ok or fr is None:
                        break
                    last_frame = fr
                    _ = det.detect(fr)
                    tr.update(sim_dets)
            finally:
                cap.release()

            pta = analyze_people_things_actions(last_frame, sim_dets, actions_observed=sim_acts, ocr_text=ocr)
            assert pta["people_count"] >= 1
            assert pta["floor_anomaly_detected"] is expect_anomaly

            for lang in ["en", "ta", "hi"]:
                rep = build_owner_requirement_report(biz, req_text, pta, language=lang, use_gemini=False)
                assert req_text in rep["owner_report"]

        # 2. Verify Flask endpoint /api/vision/pta-analyze
        res = c.post("/api/vision/pta-analyze", json={
            "business_type": "retail",
            "owner_requirement": "Detect cash counter theft",
            "detections": [{"label": "person", "confidence": 0.9}, {"label": "backpack", "confidence": 0.8}],
            "actions": ["concealment"],
            "language": "en",
            "use_gemini": False,
        }, headers=hdr)
        assert res.status_code == 200
        body = res.get_json()
        assert body["pta"]["people_count"] == 1
        assert body["pta"]["things_count"] == 1
        assert "concealment" in body["pta"]["actions"]
        assert "Detect cash counter theft" in body["owner_report"]
