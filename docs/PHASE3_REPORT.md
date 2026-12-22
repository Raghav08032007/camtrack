# Phase 3 report: events, clips and search

**Date:** 2026-12-22
**Build plan:** "CamTrack — Build Plan, Phases and Test Gates", Phase 3
**Final goal:** main events are saved as clips, retention & disk-full eviction are persisted and enforced, and plain-language search answers owner questions accurately.
**Result:** **Code, DB persistence, eviction, and 20-question search test pass; live 24-hour physical-camera clip replay remains UNTESTED.** `events_and_clips`, `clearcam_nvr_hub`, and `event_search` remain `EXPERIMENTAL` in `features.yaml`.

## 1. Features implemented in Phase 3

- **DB-persisted retention policy & floorplan (`backend/app/models.py`, migration `c2e3f4a5b6d7_add_org_retention_and_floorplan.py`, `backend/app/clearcam_routes.py`):**
  - Added `retention_days`, `max_storage_gb`, and `floorplan_json` to `Organization` so ClearCam retention policies and floorplans survive server restarts.
- **Storage retention & disk-full eviction (`backend/app/storage.py`, `POST /api/clearcam/enforce-retention`):**
  - Added `LocalStorageBackend.enforce_retention(prefix, max_bytes, retention_days)` to delete clips older than `retention_days` and evict oldest files when an organization's storage exceeds `max_bytes`.
- **Plain-language event metadata search (`backend/app/routes.py` `GET /api/events/search`):**
  - Added stopword filtering and domain synonym expansion (`night -> after_hours`, `car/vehicle/truck -> vehicle_gate`, `loiter/dwell -> loitering`, `intruder/trespass -> intrusion`, `dark/blocked -> camera_dark_blocked`, `blur -> camera_blurred`, `critical/urgent -> high`).

## 2. Test results table

| Check | Command / Source | Result | Measured / Evidence |
| :--- | :--- | :---: | :--- |
| DB persistence of ClearCam retention & floorplan | `tests/test_phase3_clips_retention_search.py` | **PASS** | Saved & verified directly on `Organization` row (`retention_days=14`, `max_storage_gb=12.5`, `floorplan_json`) |
| Age-based retention & disk-full quota eviction + tenant isolation | `tests/test_phase3_clips_retention_search.py` | **PASS** | Deleted expired + oldest clip (`200 B` freed), preserved newest clip (`100 B`), org 2 untouched |
| 20 plain-language search questions vs. ground-truth events | `tests/test_phase3_clips_retention_search.py` | **PASS** | **20 / 20** questions matched expected ground-truth event types/cameras |
| Pre/post-roll MP4 clip encoding & playback | `tests/test_phase2_nonblocking_clips_and_e2e.py` | **PASS** | Verified in regression suite |
| Full backend + edge regression suite | `pytest -q -m "not integration"` | **PASS** | **135 passed, 1 deselected, 0 warnings** (`122.83s`) |
| 24-hour physical camera clip replay | Live RTSP camera | **UNTESTED** | Requires a connected live camera or 24-hour MediaMTX replay |

## 3. Known limits

- Retention eviction runs on demand via `POST /api/clearcam/enforce-retention` (not yet scheduled as an automatic background cron job).
- Search operates over stored event metadata (up to the latest 300 events per org); visual VLM image search remains opt-in (`cloud_ai_opt_in`).
- Migration `c2e3f4a5b6d7` will be validated on MySQL 8 by GitHub Actions `migrations-mysql8` on push.

**Phase 4 has not been started.**
