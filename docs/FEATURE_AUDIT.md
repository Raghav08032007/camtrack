# CamTrack Truth Audit (Step 0)

**Date:** 2026-12-05  
**Scope:** Complete audit of `edge_core/`, `edge-agent/`, `backend/app/`, and `frontend/src/`.  
**Rule:** Every feature starts at `EXPERIMENTAL` or `DISABLED` in [`features.yaml`](../features.yaml). Nothing is promoted to `BETA` (`precision >= 70%`) or `REAL` (`precision >= 85%`, `<= 5` false alerts/camera/day, full E2E pass) without measured evidence on real video or real data.

---

## 1. Known Problems Confirmed in Codebase

| # | Problem Found | Location | Action in Step 0 / Next Steps |
| :--- | :--- | :--- | :--- |
| 1 | `edge-agent/agent.py` imports no analyzer or pack; ~140 pack functions in `edge_core/` accept pre-computed JSON inputs and nothing derives them from live video. | `edge-agent/agent.py`, `edge_core/*30_pack.py`, `edge_core/farming40_pack.py` | Marked `EXPERIMENTAL`; Step 2 builds real analyzer plugins in `edge-agent/`. |
| 2 | `training_pipeline.py` simulates training with random curves, writes 1-byte `.onnx` stubs, and `_real_training()` imports `ultralytics` (AGPL-3.0). | `edge_core/vertical_training/training_pipeline.py` | Marked `DISABLED` in `features.yaml`; hidden from nav; Step 3 deletes simulated training and replaces with Apache-2.0 YOLOX/RF-DETR. |
| 3 | `vertical_inference.py` generates `_stub_detections` with RNG when no real model exists. | `edge_core/vertical_training/vertical_inference.py` | Marked `DISABLED`; Step 2/3 removes stub fallback. |
| 4 | `worker_efficiency.py` generates synthetic worker KPIs via `np.random.default_rng` and displays them as live shift reports. | `edge_core/worker_efficiency.py`, `frontend/src/pages/WorkerEfficiencyPage.jsx` | Marked `DISABLED` and hidden from production nav; per-employee scoring excluded by policy. |
| 5 | Production falls back to COCO-80 (`yolox_s.onnx`, `yolox_nano.onnx`); zero real fine-tuned vertical weights exist. | `edge-agent/models/`, `vertical_models/` | Documented; vertical-specific models stay `DISABLED` until trained & evaluated on held-out real footage. |
| 6 | ~1 FPS on CPU; no hardware acceleration (CUDA/TensorRT/OpenVINO) or measured multi-stream capacity. | `edge-agent/detector.py` | Step 2 adds auto-detected EP + per-camera frame skip + measured streams-per-device benchmark. |
| 7 | `pyotp` missing from `backend/requirements.txt`; `Config.JWT_SECRET_KEY` has hardcoded dev fallback; Gemini cloud calls not gated by per-org opt-in + audit log. | `backend/requirements.txt`, `backend/app/config.py`, `edge_core/gemini_vision.py` | Fixed in Step 1. |
| 8 | WhatsApp and Razorpay are payload builders without live keys or verified webhook flows. | `backend/app/billing_routes.py`, `backend/app/partner_routes.py` | Marked `DISABLED` in `features.yaml` until sandbox/official API verification in Step 4. |

---

## 2. Registry Status Summary

- **EXPERIMENTAL (17):** Core Auth/RBAC, TOTP MFA, Camera Wizard/Health, Zone Intrusion & Line Cross, Rolling Clip Storage, ClearCam E2EE NVR Hub, PTA/Gemini Vision, Owner Daily Report, Incident Cases & Rules, Fire/Smoke (heuristic), Fall Detection (assistive heuristic), Gate ALPR, Retail/Restaurant/Industrial/Services/Farming cockpits.
- **DISABLED (5):** Vertical AI Simulated Training, Worker Efficiency RNG Dashboard, Static Pain Points ROI, Owner Watch Simulated Job, Live Razorpay/WhatsApp.
- **NOT_FEASIBLE / Excluded (1):** Face Recognition, Per-Employee Scoring, Emotion/Suspicion Scoring, Weapon Detection, Cross-Camera Re-ID.
