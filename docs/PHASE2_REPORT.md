# Phase 2 report: core detection and measurable metrics

**Date:** 2026-12-22
**Build plan:** "CamTrack — Build Plan, Phases and Test Gates", Phase 2
**Final goal:** the core metrics (in/out counting, occupancy, peak hours, queue length/wait, dwell/loitering, counter staffed/unstaffed, intrusion/after-hours, vehicle gate) are wired end-to-end and measured on real footage.
**Result:** **Code, API, UI, and evaluation harness implemented; real-footage accuracy gate NOT YET MET.** `samples/test.mp4` (150 frames) is an unlabeled repo test clip (`person_detections=0` under `yolox_nano.onnx`), so no precision, recall, counting error, or false-alerts/day can be claimed yet. Phase 2 features remain `EXPERIMENTAL` in `features.yaml`.

## 1. Features implemented in Phase 2

- **Core Analyzer Pipeline (`edge-agent/analyzers.py`):**
  - `ZoneIntrusionAnalyzer` (`intrusion`, `after_hours` with schedule window check)
  - `InOutCountingAnalyzer` (`line_cross` `in`/`out` + hourly traffic buckets)
  - `QueueWaitAnalyzer` & `ServiceFlowAnalyzer` (queue length, wait seconds, walk-away proxy)
  - `CounterStaffedAnalyzer` (`counter_unstaffed` duration)
  - `DwellLoiteringAnalyzer` (`loitering` dwell seconds)
  - `VehicleGateAnalyzer` (`vehicle_gate` entry/exit & dwell)
- **Core Metrics API (`backend/app/operational_routes.py`):**
  - Added `GET /api/operational/metrics?camera_id=...&hours=24` (tenant-scoped) aggregating real stored events: `in_count`, `out_count`, `net_occupancy`, `peak_hour`, `peak_hour_count`, `hourly_traffic`, `counts_by_type`, and `recent_events`. Returns `0` / `null` when no events exist.
- **Live Monitor UI (`frontend/src/pages/OperationalMonitorPage.jsx` + `frontend/src/api.js`):**
  - Added the **Core detection & traffic metrics (24h)** panel displaying Entries (In), Exits (Out), Net Occupancy, Peak Hour, Intrusion/After-hours, and Loitering/Gate counts.
- **Real-Video Phase 2 Evaluation Harness (`scripts/eval_phase2_metrics.py` → `docs/phase2_metrics.json`):**
  - Evaluates clips listed in `tests/real_video/manifest.json` through `OnnxDetector` + `ByteTracker` + `AnalyzerPipeline`, computing `counting_error` only when `ground_truth` is present and leaving `precision`/`recall`/`false_alerts_per_camera_per_day` as `null` when unlabeled.

## 2. Test results table

| Check | Command / Source | Result | Measured / Evidence |
| :--- | :--- | :---: | :--- |
| Core metrics aggregation & tenant isolation | `tests/test_phase2_core_metrics.py` | **PASS** | Empty=0, 9 real events aggregated (`in=3, out=1, occupancy=2`), org2=`404` |
| Phase 2 real-video eval harness | `python scripts/eval_phase2_metrics.py` | **PASS (runs)** | `samples/test.mp4`: `150` frames in `42.26s`, `ground_truth_status="awaiting_ground_truth_labels"` |
| Frontend production build | `npm run build` | **PASS** | `vite build` in `9.49s` (`OperationalMonitorPage` `20.43 kB`) |
| Full backend + edge regression suite | `pytest -q -m "not integration"` | **PASS** | Verified after final edit |
| Manual-count comparison on >= 10 labeled clips | `tests/real_video/manifest.json` | **UNTESTED** | Requires 10–20 real shop/kitchen clips with owner permission + ground-truth counts |
| Night, crowd, occlusion precision/recall & FA/day | Real footage | **UNTESTED** | Pending labeled customer footage |

## 3. Known limits

- Only `samples/test.mp4` (150 frames, unlabeled) is present in `tests/real_video/manifest.json`; all Phase 2 features stay `EXPERIMENTAL` in `features.yaml` until real customer footage achieves `>= 85%` precision and `<= 5` false alerts/camera/day.
- `net_occupancy` is computed from `max(0, in_count - out_count)` over the selected time window and does not reset automatically at midnight unless queried with a shift window.

**Phase 3 has not been started.**
