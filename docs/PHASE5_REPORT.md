# Phase 5 report: business packs and metric recommender

**Date:** 2026-12-22
**Build plan:** "CamTrack — Build Plan, Phases and Test Gates", Phase 5
**Final goal:** each business type (retail, restaurant, industrial/warehouse) gets the right metrics, camera-placement check, and regional location templates with honest reliability grades.
**Result:** **All automated checks pass; matching real-footage per-pack evaluation remains UNTESTED.** Every metric in `METRIC_CATALOGUE` remains `EXPERIMENTAL` until measured on real site footage.

## 1. Features implemented in Phase 5

- **Metric Catalogue & Onboarding Quiz Recommender (`edge_core/recommender.py`):**
  - `METRIC_CATALOGUE`: 12 measurable metrics across `retail`, `restaurant`, and `industrial`, each with `reliability_grade: "EXPERIMENTAL"`, required zones, `input_source`, `placement_requirements`, and `known_limits`.
  - `recommend_metrics_quiz()`: selects **5 to 8** matching metrics from `business_type`, `goals`, `camera_location`, `lighting`, `has_pos_csv`, and optional `analyze_camera_placement()` results.
  - `LOCATION_TEMPLATES`: `in_tn` (Tamil Nadu `ta`, `Asia/Kolkata`), `in_north` (North India `hi`, `Asia/Kolkata`), `in_en` (India Metro `en`, `Asia/Kolkata`), and `global_en` (`en`, `UTC`) with business hours, quiet hours, and after-hours rules.
- **Recommender & Location Template APIs (`backend/app/vertical_routes.py`):**
  - `GET /api/verticals/catalogue`
  - `POST /api/verticals/recommend` (runs `analyze_camera_placement` on uploaded `image_b64` or live camera snapshot)
  - `POST /api/verticals/location-template` (updates `Organization` quiet hours + `Site.timezone` + `AuditLog`, tenant-scoped)
- **Operations UI (`frontend/src/pages/OperationsPage.jsx`, `frontend/src/api.js`):**
  - Added the **Phase 5 · Business Packs & Metric Recommender** panel with location template selector, onboarding quiz, placement warnings, and reliability-graded metric cards.

## 2. Test results table

| Check | Command / Source | Result | Measured / Evidence |
| :--- | :--- | :---: | :--- |
| Metric catalogue reliability grades & 3 business packs (5–8 metrics) | `tests/test_phase5_recommender.py` | **PASS** | `retail`, `restaurant`, `industrial` each return 5–8 `EXPERIMENTAL` metrics |
| Camera placement check (`analyze_camera_placement`) on dark/low-res frame | `tests/test_phase5_recommender.py` | **PASS** | Scored `< 60/100` and surfaced placement warning |
| Location template application & tenant isolation | `tests/test_phase5_recommender.py` | **PASS** | Updated org quiet hours + site timezone; org 2 `404` |
| Frontend production build | `npm run build` | **PASS** | `vite build` in `3.08s` (`OperationsPage` `15.48 kB`) |
| Full backend + edge regression suite | `pytest -q -m "not integration"` | **PASS** | **140 passed, 1 deselected, 0 warnings** (`90.83s`) |
| Run each pack on matching real business footage | Real customer footage | **UNTESTED** | Requires real retail, restaurant, and factory/warehouse clips |

## 3. Known limits

- All metrics in `METRIC_CATALOGUE` remain `EXPERIMENTAL` until measured on real footage from matching sites.
- Several retail/restaurant/industrial cockpit checks remain owner-entered calculators (`HTTP 400 MISSING_INPUT` when inputs are omitted) rather than automated edge analyzers.

**Phase 6 has not been started.**
