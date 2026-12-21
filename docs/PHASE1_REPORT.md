# Phase 1 report: one-code onboarding and camera connection

**Date:** 2026-12-21
**Build plan:** "CamTrack — Build Plan, Phases and Test Gates", Phase 1
**Final goal:** a non-technical owner connects a real camera in under 10 minutes using a pairing code and one password.
**Result:** **Code implemented and unit/API-tested; real-camera gate NOT YET MET.** No physical IP cameras, NVR, or MediaMTX relay are connected to this machine, so physical onboarding paths remain `EXPERIMENTAL` / `UNTESTED`.

## 1. Features implemented in Phase 1

- **Single-use hashed pairing codes** (`PairingCode` model + Alembic migration `b1d2e3f4a5c6_add_pairing_codes.py`):
  - `POST /api/sites/<site_id>/pairing-code` (JWT owner/manager, tenant-scoped): issues a 6-character code (excludes ambiguous `0/O/1/I`), expires in 15 minutes, stores only SHA-256 `code_hash`, returns `qr_payload` (`camtrack://pair?code=...&site=...`).
  - `POST /api/edge/pair` (public, per-IP sliding-window rate limit `10 / 5 min`): validates format, existence, expiry, and single-use, marks `used_at`, creates a revocable `EdgeAgent`, and returns a fresh `ct_*` API key.
- **Plain-language RTSP error classifier** (`edge_core/onboarding_errors.py`): maps failures to `wrong_password`, `unreachable_device`, `unknown_stream_path`, `agent_offline`, `low_quality`, or `connection_failed` with owner-facing `fix_step` instructions.
- **Add Camera Wizard UI** (`frontend/src/pages/AddCameraWizardPage.jsx` + `frontend/src/api.js`): added the **One-Code Edge Pairing** panel (`Generate 6-char code`, expiry notice, QR payload).
- **Automated tests** (`tests/test_phase1_pairing_and_onboarding.py`): covers valid pairing, hashed DB storage, tenant isolation, invalid format (`400`), wrong code (`401`), reused code (`410`), expired code (`410`), brute-force rate limiting (`429`), and error classification.
- **Registry status:** `edge_agent_ingest` and `camera_connection_wizard` remain `EXPERIMENTAL` in `features.yaml` (not promoted until measured on real cameras).

## 2. Test results table

| Scenario | Camera / Brand | Result | Measured / Evidence |
| :--- | :--- | :---: | :--- |
| Pairing code issue, hash-only DB, exchange, expiry, reuse, wrong code, brute-force 429, IDOR | API test (SQLite) | **PASS** | `tests/test_phase1_pairing_and_onboarding.py` |
| Error classifier (`wrong_password`, `unreachable_device`, `unknown_stream_path`, `agent_offline`, `low_quality`) | Unit test | **PASS** | `tests/test_phase1_pairing_and_onboarding.py` |
| Full backend + edge regression suite | Automated | **PASS** | `pytest -q -m "not integration"` → **129 passed, 1 deselected** (`52.55s`) |
| Frontend production build (with pairing UI) | Vite | **PASS** | `npm run build` → **built in 2.16s** (`AddCameraWizardPage` `6.41 kB`) |
| Connect 3 real camera brands + 1 NVR | Physical hardware | **UNTESTED** | No physical IP cameras or NVR available on this machine |
| First-time tester setup under 10 minutes | Clean PC + real camera | **UNTESTED** | Requires clean PC + physical camera or phone RTSP app |
| Router restart & DHCP IP-change auto-recovery | Physical LAN | **UNTESTED** | Requires live router & ONVIF camera |
| 2-hour live RTSP stream (dropped frames, CPU, RAM) | MediaMTX / real RTSP | **UNTESTED** | MediaMTX relay not running on this machine |
| Interactive Playwright/Chrome E2E | Browser | **UNTESTED** | Chrome remote debugging / Playwright not available |

## 3. Known limits

- Pairing rate limiting is in-process per worker (not shared across multiple backend workers).
- Single-file PyInstaller / Windows installer packaging is not built yet.
- Alembic migration `b1d2e3f4a5c6_add_pairing_codes.py` was not yet executed against a live MySQL 8 container in this turn (CI `migrations-mysql8` will run it on push).
- DHCP IP-change auto-rediscovery by MAC/ONVIF ID requires a real LAN/ONVIF test camera to validate end-to-end.
- Local `.env` `FERNET_KEY` still needs rotation (carried over from Phase 0).

**Phase 2 has not been started.**
