"""Multi-sample accuracy benchmark across all CamTrack AI, Streaming & 5-Business features."""

from __future__ import annotations

import base64
import os
import sys
import tempfile
import time
from unittest.mock import patch

import cv2
import numpy as np
from cryptography.fernet import Fernet

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
EDGE_DIR = os.path.join(ROOT, "edge-agent")
if EDGE_DIR not in sys.path:
    sys.path.insert(0, EDGE_DIR)

from backend.app import create_app  # noqa: E402
from buffer import RollingClipBuffer  # noqa: E402
from detector import OnnxDetector  # noqa: E402
from edge_core.bytetrack import ByteTracker  # noqa: E402
from edge_core.colibri_client import ask_colibri_copilot, verify_snapshot_with_colibri  # noqa: E402
from zones import crossed_line, point_in_polygon  # noqa: E402


def _eval_group(name: str, checks: list[tuple[str, bool]], t0: float) -> dict:
    passed = sum(1 for _, ok in checks if ok)
    total = len(checks)
    acc = round((passed / total) * 100.0, 2) if total else 0.0
    ms = round((time.perf_counter() - t0) * 1000.0, 1)
    failed = [label for label, ok in checks if not ok]
    return {"group": name, "passed": passed, "total": total, "accuracy_100": acc, "ms": ms, "failed": failed}


def run_benchmark() -> list[dict]:
    results: list[dict] = []

    # 1. Edge AI Vision, Tracking, Zones, Clip Buffer & Colibri (Multi-Sample)
    t0 = time.perf_counter()
    ai_checks: list[tuple[str, bool]] = []
    for model_name, expected_size in [("yolox_s.onnx", (640, 640)), ("yolox_nano.onnx", (416, 416))]:
        det = OnnxDetector(os.path.join(EDGE_DIR, "models", model_name), conf_threshold=0.35)
        ai_checks.append((f"{model_name}_shape", det.input_size == expected_size))
        for bg in [(0, 0, 0), (220, 220, 220), (40, 120, 80)]:
            fr = np.full((480, 640, 3), bg, dtype=np.uint8)
            out = det.detect(fr)
            ai_checks.append((f"{model_name}_bg_{bg}", isinstance(out, list)))

    # ByteTracker multi-frame ID stability (5 steps with realistic frame-to-frame overlap)
    tr = ByteTracker()
    track_ids = []
    for step in range(5):
        x = 0.1 + step * 0.02
        res = tr.update([{"bbox": [x, 0.2, x + 0.15, 0.6], "confidence": 0.9, "class_name": "person"}])
        if res:
            track_ids.append(res[0]["track_id"])
    ai_checks.append(("bytetrack_5_frames_stable_id", len(track_ids) == 5 and len(set(track_ids)) == 1))

    # Zone Geometry (6 labeled samples: 3 inside/outside, 3 line cross/non-cross)
    poly = [{"x": 0.2, "y": 0.2}, {"x": 0.8, "y": 0.2}, {"x": 0.8, "y": 0.8}, {"x": 0.2, "y": 0.8}]
    ai_checks.append(("poly_inside_1", point_in_polygon(0.5, 0.5, poly) is True))
    ai_checks.append(("poly_inside_2", point_in_polygon(0.3, 0.7, poly) is True))
    ai_checks.append(("poly_outside_1", point_in_polygon(0.1, 0.1, poly) is False))
    line = [{"x": 0.5, "y": 0.1}, {"x": 0.5, "y": 0.9}]
    ai_checks.append(("line_cross_lr", crossed_line((0.3, 0.5), (0.7, 0.5), line) is True))
    ai_checks.append(("line_cross_rl", crossed_line((0.7, 0.5), (0.3, 0.5), line) is True))
    ai_checks.append(("line_no_cross", crossed_line((0.2, 0.5), (0.4, 0.5), line) is False))

    # RollingClipBuffer (2 samples)
    buf = RollingClipBuffer(fps=10.0, pre_seconds=1.0)
    for _ in range(5):
        buf.push(np.zeros((240, 320, 3), dtype=np.uint8))
    ai_checks.append(("clip_mp4_bytes", len(buf.encode_mp4([])) > 0))
    ai_checks.append(("snapshot_bbox", len(buf.snapshot_with_bboxes(np.zeros((240, 320, 3), dtype=np.uint8), [{"bbox": [0.1, 0.1, 0.5, 0.5], "label": "person", "confidence": 0.9}])) > 0))

    # Colibri VLM & Copilot (online mock + offline fallback)
    with patch("edge_core.colibri_client._post_chat_completions", return_value={"choices": [{"message": {"content": "Hardhat OK"}}]}):
        ai_checks.append(("colibri_vlm_online", verify_snapshot_with_colibri(b"jpg")["online"] is True))
        ai_checks.append(("colibri_copilot_ta", ask_colibri_copilot("Status?", "OK", "ta")["online"] is True))
    ai_checks.append(("colibri_offline_safe", verify_snapshot_with_colibri(b"jpg", base_url="http://127.0.0.1:59999/v1", timeout=0.2)["online"] is False))
    results.append(_eval_group("Edge AI, Tracking, Zones & Colibri", ai_checks, t0))

    # Create isolated Flask app for all 5 Business Verticals + Streaming
    key = Fernet.generate_key().decode()
    with tempfile.TemporaryDirectory() as tmp_dir:
        app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "FERNET_KEY": key,
            "JWT_SECRET_KEY": "benchmark-jwt-secret-key-at-least-32-bytes",
            "STORAGE_DIR": tmp_dir,
            "ENABLE_SCHEDULER": False,
        })
        c = app.test_client()
        reg = c.post("/api/auth/register", json={
            "organization_name": "Benchmark Multi-Biz",
            "name": "Tester",
            "email": "bench@camtrack.local",
            "password": "password123",
        })
        tok = reg.get_json()["access_token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        # 2. Streaming, Auth, Repo Map & OpenAPI (Multi-sample)
        t0 = time.perf_counter()
        core_checks = []
        site = c.post("/api/sites", json={"name": "Bench Site"}, headers=hdr).get_json()
        cam = c.post("/api/cameras", json={"name": "Cam 1", "rtsp_url": "rtsp://127.0.0.1:8554/s1", "site_id": site["id"]}, headers=hdr).get_json()
        core_checks.append(("stream_url_mjpeg", "/mjpeg" in c.get(f"/api/cameras/{cam['id']}/stream-url", headers=hdr).get_json().get("mjpeg_url", "")))
        core_checks.append(("mjpeg_unauth_401", c.get(f"/api/cameras/{cam['id']}/mjpeg?token=bad").status_code == 401))
        core_checks.append(("repo_map_21plus", c.get("/api/vision/repo-map", headers=hdr).get_json().get("total_repos", 0) >= 21))
        core_checks.append(("openapi_240plus", len(c.get("/api/openapi.json", headers=hdr).get_json().get("paths", {})) >= 240))
        core_checks.append(("rtsp_presets", len(c.get("/api/cameras/rtsp-presets", headers=hdr).get_json().get("presets", [])) >= 3))
        results.append(_eval_group("Core Platform, Streaming & Repo Map", core_checks, t0))

        # 3. Business 1: Retail (Multi-sample across endpoints)
        t0 = time.perf_counter()
        r_checks = []
        r_checks.append(("retail_cmd_center", c.get("/api/retail/command-center", headers=hdr).status_code == 200))
        for ep, payload in [
            ("/api/retail30/pos/sweethearting", {"cashier_scans": 2, "bagged_items": 5}),
            ("/api/retail30/pos/sweethearting", {"cashier_scans": 3, "bagged_items": 3}),
            ("/api/retail30/lp/bob-check", {"items_under_cart": 2}),
            ("/api/retail30/lp/eas-bypass", {"tag_removed_in_aisle": True}),
            ("/api/retail30/inv/chiller-door", {"open_minutes": 8.0}),
            ("/api/retail30/cx/priority-queue", {"elderly_waiting": 2}),
            ("/api/retail30/cx/abandoned-cart", {"unattended_minutes": 15.0}),
        ]:
            r_checks.append((ep, c.post(ep, json=payload, headers=hdr).status_code == 200))
        for get_ep in ["/api/retail30/summary/morning-brief?lang=ta", "/api/retail30/summary/highlights", "/api/retail30/summary/store-leaderboard"]:
            r_checks.append((get_ep, c.get(get_ep, headers=hdr).status_code == 200))
        results.append(_eval_group("Business 1: Retail & Showrooms", r_checks, t0))

        # 4. Business 2: Restaurant & Kitchen (Multi-sample)
        t0 = time.perf_counter()
        k_checks = []
        for lang in ["en", "ta", "hi"]:
            res = c.get(f"/api/restaurant/command-center?lang={lang}", headers=hdr)
            k_checks.append((f"rest_cmd_{lang}", res.status_code == 200 and bool(res.get_json().get("whatsapp_summary"))))
        k_checks.append(("fssai_audit", c.get("/api/restaurant/fssai-audit", headers=hdr).status_code == 200))
        k_checks.append(("packing_proof", c.post(f"/api/cameras/{cam['id']}/packing-proof", json={"order_id": "SWG-101", "platform": "Swiggy", "items_count": 3}, headers=hdr).status_code in (200, 201)))
        k_checks.append(("kitchen_check", c.post(f"/api/cameras/{cam['id']}/kitchen-check", json={"simulate_kitchen": True}, headers=hdr).status_code == 200))
        k_checks.append(("cold_storage", c.post(f"/api/cameras/{cam['id']}/cold-storage-check", json={"door_open_seconds": 150, "after_hours": False}, headers=hdr).status_code == 200))
        results.append(_eval_group("Business 2: Restaurant & Kitchen", k_checks, t0))

        # 5. Business 3: Industrial & Factory (Multi-sample)
        t0 = time.perf_counter()
        i_checks = []
        i_checks.append(("ind_cmd", c.get("/api/industrial/command-center", headers=hdr).status_code == 200))
        i_checks.append(("ind_audit", c.get("/api/industrial/safety-audit-pack", headers=hdr).status_code == 200))
        for ep, payload in [
            ("/api/industrial30/safety/hardhat", {"workers": 10, "compliant": 7}),
            ("/api/industrial30/safety/hardhat", {"workers": 10, "compliant": 10}),
            ("/api/industrial30/safety/chemical-spill", {"spill_area_pct": 12.0}),
            ("/api/industrial30/prod/oee", {"running_minutes": 420, "planned_minutes": 480}),
            ("/api/industrial30/prod/conveyor-jam", {"stopped_seconds": 90}),
            ("/api/industrial30/wh/pallet-tilt", {"tilt_degrees": 18.0}),
            ("/api/industrial30/wh/weighbridge", {"visual_fill_pct": 55, "declared_tonnes": 10}),
        ]:
            i_checks.append((ep, c.post(ep, json=payload, headers=hdr).status_code == 200))
        i_checks.append(("ind_brief_hi", c.get("/api/industrial30/summary/morning-brief?lang=hi", headers=hdr).status_code == 200))
        results.append(_eval_group("Business 3: Industrial & Factory", i_checks, t0))

        # 6. Business 4: Services & Campus (6 Sectors, Multi-sample)
        t0 = time.perf_counter()
        s_checks = []
        for sec in ["clinic", "school", "society", "petrol_pump", "salon_gym", "hotel"]:
            s_checks.append((f"sector_{sec}", c.get(f"/api/services/command-center?sector={sec}", headers=hdr).status_code == 200))
        for ep, payload in [
            ("/api/services30/clinic/triage-crowd", {"waiting_patients": 18}),
            ("/api/services30/school/bus-boarding", {"unattended_child": True}),
            ("/api/services30/society/ev-parking", {"non_ev_in_ev_bay": True}),
            ("/api/services30/petrol/dispenser-tamper", {"tamper_detected": True}),
            ("/api/services30/salon/locker-watch", {"loiter_seconds": 95}),
            ("/api/services30/hotel/pool-safety", {"child_near_pool_alone": True}),
        ]:
            s_checks.append((ep, c.post(ep, json=payload, headers=hdr).status_code == 200))
        results.append(_eval_group("Business 4: Services & Campus (6 Sectors)", s_checks, t0))

        # 7. Business 5: Smart Farming (Positive + Negative Multi-Samples)
        t0 = time.perf_counter()
        f_checks = []
        # Positive (alert=True) vs Negative (alert=False) accuracy checks
        f_cases = [
            ("/api/farming40/crop/wild-animal", {"count": 2}, "breach", True),
            ("/api/farming40/crop/wild-animal", {"count": 0}, "breach", False),
            ("/api/farming40/crop/fire-smoke", {"smoke_confidence": 0.9}, "alert", True),
            ("/api/farming40/crop/fire-smoke", {"smoke_confidence": 0.1}, "alert", False),
            ("/api/farming40/livestock/cattle-headcount", {"expected": 40, "detected": 37}, "alert", True),
            ("/api/farming40/livestock/cattle-headcount", {"expected": 40, "detected": 40}, "alert", False),
            ("/api/farming40/storage/cold-door", {"open_minutes": 10.0, "room_temp_c": 8.0}, "alert", True),
            ("/api/farming40/storage/cold-door", {"open_minutes": 1.0, "room_temp_c": 3.5}, "alert", False),
            ("/api/farming40/ops/sprayer-ppe", {"workers": 4, "ppe_compliant": 2}, "alert", True),
            ("/api/farming40/ops/sprayer-ppe", {"workers": 4, "ppe_compliant": 4}, "alert", False),
        ]
        for ep, payload, key_name, expected_val in f_cases:
            res = c.post(ep, json=payload, headers=hdr)
            ok = res.status_code == 200 and res.get_json().get(key_name) is expected_val
            f_checks.append((f"{ep}_{expected_val}", ok))
        for lang in ["en", "ta", "hi"]:
            f_checks.append((f"farm_brief_{lang}", c.get(f"/api/farming40/summary/morning-brief?lang={lang}", headers=hdr).status_code == 200))
        results.append(_eval_group("Business 5: Smart Farming (40 Modules)", f_checks, t0))

        # 8. ClearCam NVR, PTA, Vertical AI, Pain Points & Worker Efficiency
        t0 = time.perf_counter()
        adv_checks = []
        adv_checks.append(("clearcam_pipeline", c.get("/api/clearcam/pipeline-status", headers=hdr).status_code == 200))
        adv_checks.append(("clearcam_timeline", c.get("/api/clearcam/nvr-timeline", headers=hdr).status_code == 200))
        adv_checks.append(("pta_analyze", c.post("/api/vision/pta-analyze", json={"vertical": "retail", "owner_requirement": "Check shoplifting and cashier idle"}, headers=hdr).status_code == 200))
        adv_checks.append(("vertical_models", c.get("/api/verticals/models", headers=hdr).status_code == 200))
        adv_checks.append(("vertical_infer_retail", c.post("/api/verticals/infer/retail", json={"frame_shape": [240, 320, 3]}, headers=hdr).status_code == 200))
        adv_checks.append(("pain_points_dash", c.get("/api/pain-points/dashboard", headers=hdr).status_code == 200))
        adv_checks.append(("pain_roi_retail", c.get("/api/pain-points/roi/retail", headers=hdr).status_code == 200))
        adv_checks.append(("efficiency_dash", c.get("/api/efficiency/dashboard?n_workers=6", headers=hdr).status_code == 200))
        adv_checks.append(("efficiency_shift_rest", c.post("/api/efficiency/shift/restaurant", json={"n_workers": 6, "shift": "morning"}, headers=hdr).status_code == 200))
        adv_checks.append(("efficiency_prompt_eval", c.post("/api/efficiency/prompt/evaluate/restaurant", json={"prompt": "Alert if table waiting >5 min or chef slow"}, headers=hdr).status_code == 200))
        results.append(_eval_group("ClearCam, PTA, Vertical AI, Pain & Efficiency", adv_checks, t0))

    return results


if __name__ == "__main__":
    groups = run_benchmark()
    total_p = sum(g["passed"] for g in groups)
    total_n = sum(g["total"] for g in groups)
    overall = round((total_p / total_n) * 100.0, 2) if total_n else 0.0
    print(f"=== CAMTRACK MULTI-SAMPLE ACCURACY SCORECARD (OVERALL: {overall}/100 | {total_p}/{total_n}) ===")
    for g in groups:
        print(f"  {g['group']:<42} | {g['passed']:>2}/{g['total']:<2} | {g['accuracy_100']:>6.2f}/100 | {g['ms']:>6.1f} ms")
        if g["failed"]:
            print(f"    FAILED: {g['failed']}")
