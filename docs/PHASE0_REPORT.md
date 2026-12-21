# Phase 0 report: truth audit and foundation

**Date:** 2026-12-21
**Build plan:** "CamTrack — Build Plan, Phases and Test Gates", Phase 0
**Final goal:** the product stops showing anything fake and has a safe base.
**Result:** **Met for the code.** All Phase 0 checks pass locally. Two items are outside what can be checked on this machine (see "Not done").

## 1. Test gate

The build plan's Phase 0 gate is: the full test suite passes in CI; a code search finds no random or hardcoded values returned as detections; every feature has a status.

| Check | Command | Result | Evidence |
| :--- | :--- | :---: | :--- |
| Full backend + edge test suite | `pytest -q -m "not integration"` | **PASS** | 127 passed, 1 deselected (36 s) |
| Truth gate: no fake-output patterns in production code | `pytest tests/test_phase0_truth.py` | **PASS** | 4 passed; a planted `np.random` line and a `* 250` rupee line were both caught before being removed |
| Guard tests (cloud-AI opt-in, required inputs, no guessed camera, null for no data) | `pytest tests/test_phase0_guards.py` | **PASS** | 6 passed |
| Registry: every feature has a status, nothing REAL/BETA, DISABLED answers 404 | `pytest tests/test_step0_feature_registry.py` | **PASS** | 5 passed |
| Tenant isolation (IDOR) | existing cross-org assertions in 14 test files + new emergency-share test | **PASS** | user B gets 404 on user A's cameras, events, snapshots, shares |
| Migrations on MySQL 8 | `flask db upgrade && flask db downgrade base && flask db upgrade && flask db check` against `mysql:8.0` (8.0.46) in Docker | **PASS** | full cycle ran; "No new upgrade operations detected" (models match schema). First attempt **failed** on MySQL (FK-backed index drop) and was fixed; SQLite would not have caught it |
| Lint (syntax, undefined names, unused imports) | `ruff check --select E9,F63,F7,F82,F401` | **PASS** | found 2 dead-code undefined names and 32 unused imports; all fixed |
| Secrets scan of git history | `gitleaks git` with `.gitleaks.toml` | **PASS** | 0 leaks after allowlisting test-only fixture secrets |
| Frontend build | `npm run build` | **PASS** | main bundle 239 kB; hls.js (599 kB) loads only when a stream plays |
| Detector speed on sample clip | `python scripts/eval_real_video.py` | **PASS (runs)** | yolox_nano 13.6 ms/frame, yolox_s 139 ms/frame on this CPU. Speed only, no accuracy claimed |
| MediaMTX live-stream integration test | `pytest -m integration` | **NOT RUN** | needs a running MediaMTX relay; belongs to Phase 1 |
| CI on GitHub | push to `main` | **NOT RUN** | workflow rewritten and validated locally; it has not run on GitHub because nothing was pushed |

## 2. Changes

**Removed** (about 13,800 lines across 131 files): farming40, industrial30, services30, retail30, pack20, pain points, worker efficiency, owner-watch and its tables, vertical-AI stub inference and market tiers, repo-map, audio/energy/deterrence/fleet/jewellery/pharmacy/FSSAI/WhatsApp-P&L endpoints, marketplace and SOC2 readiness, fake PTZ, static pipeline status, the synthetic accuracy benchmark, the mock "real camera" script, 5 frontend pages, 7 unused components, 13 test files for removed modules, 4 superseded docs, about 30 leftover `tmp*/` folders.

**Fixed:**
- Camera checks take an uploaded image or a live snapshot only (`backend/app/frames.py`).
- Measured and owner-supplied values are required, no defaults (`backend/app/validation.py`, HTTP 400 `MISSING_INPUT`).
- No invented money; no "100%" for no data; no events attached to a guessed camera.
- Cloud-AI egress guard shared and extended to ClearCam VLM summary and image search (`backend/app/cloud_ai.py`).
- Emergency share now checks the camera belongs to the caller's organisation.
- DISABLED features answer 404; features can own several path prefixes.
- Edge agent: ONNX only; test detector moved to `tests/fixtures/`; one tracker (ByteTrack) and one zone-geometry implementation.
- Demo password no longer pre-filled or shown on the login page in production builds; `backend/seed.py` refuses to run outside development.
- Landing page no longer advertises removed features.

**Added:** `tests/test_phase0_truth.py`, `tests/test_phase0_guards.py`, `tests/fixtures/`, migration `a0c1e2d3f4b5`, `requirements-dev.txt`, `.gitleaks.toml`, rewritten CI (lint + gitleaks, full tests, MySQL 8 migration cycle, frontend build).

## 3. Registry summary (`features.yaml`)

| REAL | BETA | EXPERIMENTAL | DISABLED | NOT_FEASIBLE |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 0 | 19 | 1 | 3 |

Each feature names the plan phase that must measure it. Details: [`docs/FEATURE_AUDIT.md`](FEATURE_AUDIT.md).

## 4. Not done and known limits

- **Action needed from you:** your local `.env` `FERNET_KEY` equals the key that was committed in `.github/workflows/ci.yml` (commit 3669704). Treat it as public. Rotating it means re-encrypting stored camera URLs and Telegram tokens; that will be done in Phase 1 with a re-encryption script, or sooner if you ask.
- CI has not yet run on GitHub (nothing pushed).
- The test suite runs on SQLite; only migrations are tested on MySQL 8.
- Several retail/restaurant/industrial checks are still owner-entered calculators rather than analyzer output. They are honest now (inputs required), but Phase 5 must wire them to live analyzers.
- ClearCam retention policy and floorplan are stored in memory (lost on restart). Phase 3.
- Rate limiting is in-process (per worker), not shared across processes.
- Nothing has been measured on real camera footage. That starts in Phase 1 (cameras) and Phase 2 (labelled clips).
