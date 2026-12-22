# Phase 6 report: staff roster, consent-based work summaries and theft exceptions

**Date:** 2026-12-22
**Build plan:** "CamTrack — Build Plan, Phases and Test Gates", Phase 6
**Final goal:** useful staff and POS/gate exception insight without unfair accusations, face recognition, or per-employee efficiency scores.
**Result:** **All automated checks pass; live shift comparison against a manual paper log and a real business-day POS false-flag measurement remain UNTESTED.** Features remain `EXPERIMENTAL` in `features.yaml`.

## 1. Features implemented in Phase 6

- **Opt-In Staff Roster & Shift Check-In (`backend/app/models.py`, migration `d3f4a5b6c7e8_phase6_roster_and_pos_review.py`, `backend/app/ops_routes.py`):**
  - Added `StaffMember` (name, badge/QR code, assigned zone type, explicit `consent_granted` + `consent_recorded_at`) and `ShiftCheckIn` (badge/QR/roster check-in & check-out).
  - `POST /api/staff/checkin` strictly rejects check-in (`403`) if `consent_granted` is false.
- **Per-Shift Presence Summary (`GET /api/staff/shift-summary`):**
  - Matches the shift window against anonymous `service_observation` counter-zone samples to compute `shift_minutes`, `time_at_post_minutes`, and `away_from_post_minutes`. Explicitly omits any efficiency or productivity score.
- **POS / Gate Exception Human Review (`PATCH /api/pos/exceptions/<id>/review`, `GET /api/pos/exceptions`):**
  - Added `review_status` (`pending_review` | `confirmed` | `dismissed`), `review_notes`, `reviewed_at`, audit logging (`REVIEW_POS_EXCEPTION`), and live `false_flag_rate_pct` tracking across reviewed exceptions.
- **Operations UI (`frontend/src/pages/OperationsPage.jsx`, `frontend/src/api.js`):**
  - Added **Phase 6 · Opt-In Staff Roster & Time-at-Post** and **Confirm / Dismiss** human-review buttons + false-flag rate display on **POS Billing Exception Matcher**.

## 2. Test results table

| Check | Command / Source | Result | Measured / Evidence |
| :--- | :--- | :---: | :--- |
| Opt-in consent enforcement, badge/QR shift summary & no efficiency score | `tests/test_phase6_roster_and_exceptions.py` | **PASS** | Unconsented check-in=`403`; 60m shift with 3/4 counter samples=`45.0m` at post / `15.0m` away; no efficiency fields; org 2 isolated |
| POS exception human review (`confirmed`/`dismissed`) & false-flag rate | `tests/test_phase6_roster_and_exceptions.py` | **PASS** | 1 confirmed + 1 dismissed = `50.0%` false-flag rate; org 2=`404` |
| Frontend production build | `npm run build` | **PASS** | `vite build` in `5.93s` (`OperationsPage` `19.94 kB`) |
| Full backend + edge regression suite | `pytest -q -m "not integration"` | **PASS** | **142 passed, 1 deselected, 0 warnings** (`107.36s`) |
| Live shift compared against manual shift log | Real site | **UNTESTED** | Requires a real shop shift with opt-in staff |
| Real business-day POS false-flag rate | Real POS export + camera | **UNTESTED** | Requires real POS CSV + synced site camera |

## 3. Known limits

- Time-at-post relies on anonymous counter-zone `service_observation` presence during the checked-in shift window; when multiple staff share a counter zone, presence reflects zone coverage rather than individual identification.
- Migration `d3f4a5b6c7e8` will be validated on MySQL 8 by GitHub Actions `migrations-mysql8` on push.

**Phase 7 has not been started.**
