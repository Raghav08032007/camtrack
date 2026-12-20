# CamTrack Release Summary & Truth Report (Step 7)

**Date:** 2026-12-20  
**Source of Truth:** [`features.yaml`](../features.yaml) · [`docs/TEST_RESULTS.md`](TEST_RESULTS.md) · [`docs/test_results.json`](test_results.json) · [`docs/INTEGRATIONS_SETUP.md`](INTEGRATIONS_SETUP.md)

---

## 1. Honest Feature Status Breakdown

| Status | Features | Reason / Evidence |
| :--- | :--- | :--- |
| **EXPERIMENTAL** | Multi-Tenant Auth/RBAC, TOTP MFA (`pyotp`), Camera Connection Wizard & Health, Zone Intrusion & Line Cross, Rolling Clip Storage, ClearCam E2EE NVR Hub, PTA + Opt-in Cloud Gemini, Owner Daily Report, Incident Cases & Rules, Metadata Event Search, Continuous Ring NVR Buffer, Visual Fire/Smoke (heuristic), Assistive Fall (heuristic), Gate Vehicle/ALPR, Retail/Restaurant/Industrial/Services/Farming Cockpits | Core unit/API/security tests and real `samples/test.mp4` capacity & health checks pass; promoted to `BETA`/`REAL` only after 2-hour 4-stream MediaMTX soak test and ground-truth precision/recall >= 70% / >= 85% across labeled customer clips. |
| **DISABLED** | `vertical_ai_simulated_training`, `worker_efficiency_simulated`, `pain_points_static_catalog`, `owner_watch_simulated_job`, `billing_razorpay_whatsapp_live` | Simulated training/RNG metrics/stub detections were removed or hidden from production nav & gated behind `features.yaml` (`403 FEATURE_DISABLED`); WhatsApp & Razorpay require live credentials. |
| **NOT_FEASIBLE** | Face Recognition, Per-Employee Scoring, Emotion/Suspicion Scoring, Weapon Detection, Cross-Camera Re-ID | Explicitly excluded by privacy & product policy. |

---

## 2. Measured Hardware Capacity (On This Machine)

Measured on `samples/test.mp4` (`640x360`, 25 frames, 3 repeated runs, `CPUExecutionProvider`):
- **`yolox_nano.onnx` (Apache-2.0):** `13.55 ± 1.45 ms/frame` (**`74.40 ± 8.11 FPS`**) -> **14 simultaneous streams @ 5 FPS**.
- **`yolox_s.onnx` (Apache-2.0):** `91.86 ± 1.95 ms/frame` (**`10.89 ± 0.23 FPS`**) -> **2 streams @ 5 FPS**.
- Acceleration: `OnnxDetector` auto-detects `TensorrtExecutionProvider`, `CUDAExecutionProvider`, `OpenVINOExecutionProvider`, falling back cleanly to `CPUExecutionProvider`.

---

## 3. Security & Privacy Notes

- **Secrets & Startup:** Production startup raises `RuntimeError` if `FERNET_KEY` is missing or `JWT_SECRET_KEY` is missing/weak/dev-default (`backend/app/__init__.py`).
- **Cloud AI Privacy Gate:** `Organization.cloud_ai_opt_in` defaults to `False`. Any frame egress to Gemini requires opt-in and records `AuditLog(action="cloud_ai_frame_egress")`.
- **Rate Limiting & Headers:** Sliding-window rate limiting on `/api/auth/*` and `/api/vision/*` (`429 RATE_LIMITED`), plus `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, and `Content-Security-Policy`.
- **Database Migrations:** Alembic `migrations/` initialized and verified with `flask db migrate`, `flask db downgrade base`, and `flask db upgrade` on MySQL 8 (`camtrack_alembic_test`).
- **Setup Guides:** See [`docs/WHATSAPP_SETUP.md`](WHATSAPP_SETUP.md) and [`docs/REMOTE_ACCESS.md`](REMOTE_ACCESS.md).

---

## 4. Pain-Point Resolution Table

| Business Pain Point | Status | Evidence / Notes |
| :--- | :---: | :--- |
| False-alarm fatigue | **partly** | Per-zone cooldowns, motion pre-filter, `features.yaml` experimental gating, and alert thumbs feedback exist; long-horizon false-alert/day measurement on customer RTSP streams still pending. |
| Silent offline cameras | **solved** | 30s edge heartbeats + 90s APScheduler offline sweeper + `CameraHealthAnalyzer` (dark/blocked, blurred, moved). |
| Hard footage search | **solved** | `GET /api/events/search` plain-language metadata search + `ContinuousRingRecorder` segment index + rolling clips. |
| No billing link | **partly** | `edge_core/pos_matching.py` matches POS CSV timestamps with counter activity for **human review**; live POS webhook connectors & live Razorpay billing remain disabled. |
| Multi-branch comparison | **partly** | Multi-tenant org/site isolation & per-site dashboards implemented; cross-branch benchmark requires real deployed streams. |
| Slow setup | **solved** | Camera connection wizard, RTSP preset library, ONVIF discovery, QR installer onboarding, and `docker-compose.yml`. |
| English-only UX | **solved** | Full English, Tamil (`தமிழ்`), and Hindi (`हिन्दी`) translations + language selector. |
| Evidence & disputes | **solved** | Pre/post-event MP4 clips, annotated snapshots, Fernet E2EE storage, and emergency share tokens. |
| Staff privacy | **solved** | Face blur on by default, Cloud AI opt-in off by default + audit log, and policy exclusion of face recognition / per-employee scoring. |

---

## 5. Exact Checks Passed & Not Run / Failed

- **Passed:**
  - `.\.venv\Scripts\python.exe -m pytest -q -m "not integration" --basetemp=F:\camtrack\.pytest_tmp` -> **201 passed**, 1 deselected (`integration`)
  - `flask db downgrade base && flask db upgrade` on MySQL 8 (`camtrack_alembic_test`) -> **passed (`ALEMBIC_MYSQL8_UPGRADE_DOWNGRADE_OK`)**
  - `.\.venv\Scripts\python.exe scripts\eval_real_video.py` on `samples/test.mp4` -> **passed** (`docs/test_results.json`, `docs/TEST_RESULTS.md`)
  - `frontend/ npm run build` -> **built cleanly** (`✓ built in 3.17s`)
- **Not Run in This Pass (Out-of-Scope / Environment):**
  - 2-hour 4-stream MediaMTX RTSP soak test and Playwright browser E2E (`playwright` not installed; network downloads blocked by Windows TLS proxy).
  - `git push origin main` blocked on this machine by Windows TLS proxy (`schannel: SEC_E_UNTRUSTED_ROOT`).
