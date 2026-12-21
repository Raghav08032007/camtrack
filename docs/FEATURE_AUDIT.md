# CamTrack feature audit

**Date:** 2026-12-21 (Phase 0)
**Source of truth:** [`features.yaml`](../features.yaml). This page explains it.

Nothing is `REAL` or `BETA`. No feature has been measured on labelled real customer footage yet, and the build plan's promotion gates (BETA ≥ 70% precision, REAL ≥ 85% precision with ≤ 5 false alerts per camera per day and a passing end-to-end test) need that measurement.

## Status counts

| Status | Count |
| :--- | ---: |
| REAL | 0 |
| BETA | 0 |
| EXPERIMENTAL | 19 |
| DISABLED | 1 |
| NOT_FEASIBLE | 3 |

## Features and the phase that must measure them

| Feature | Status | Input source | Measured in phase | Main limit today |
| :--- | :--- | :--- | :---: | :--- |
| Multi-tenant auth and roles | EXPERIMENTAL | manual | 7 | Security gate (auth bypass, IDOR, injection) not run |
| TOTP MFA | EXPERIMENTAL | manual | 7 | No recovery codes |
| Edge agent ingest and heartbeat | EXPERIMENTAL | telemetry | 1 | No pairing code yet; API key is pasted |
| Camera connection, presets, ONVIF, health | EXPERIMENTAL | manual | 1 | Never tested on a physical camera or NVR |
| Zones, intrusion, line crossing | EXPERIMENTAL | detector | 2 | COCO YOLOX + ByteTrack; no precision/recall on real footage |
| Events, clips, snapshots | EXPERIMENTAL | detector | 3 | No retention or disk-full handling |
| Clip vault, NVR timeline | EXPERIMENTAL | detector | 3 | Retention policy and floorplan held in memory |
| Event search | EXPERIMENTAL | none | 3 | 20-question ground-truth check not run |
| Telegram and web push alerts | EXPERIMENTAL | webhook | 4 | No real bot token tested |
| Owner reports (EN/TA/HI) | EXPERIMENTAL | telemetry | 4 | Report vs event-log reconciliation not run on real data |
| Owner rules, prompt-to-rule, service monitor | EXPERIMENTAL | tracker | 4 | 20-prompt conversion test not run |
| Cloud AI (Gemini), opt-in | EXPERIMENTAL | frame | 4 | Off by default; every egress audit-logged |
| Incident cases, panic, evidence packs | EXPERIMENTAL | manual | 6 | Human-review only |
| POS import and exception review | EXPERIMENTAL | pos_csv | 6 | False-flag rate not measured |
| Retail pack | EXPERIMENTAL | frame | 5 | OpenCV heuristics; several checks still take owner-entered numbers |
| Restaurant pack | EXPERIMENTAL | manual | 5 | Mostly owner-entered numbers |
| Industrial / gate pack | EXPERIMENTAL | detector | 5 | Plate locator has no OCR accuracy; PPE is a colour heuristic |
| Fire/smoke hint | EXPERIMENTAL | frame | 5 | Heuristic, not a fire alarm |
| Fall hint | EXPERIMENTAL | detector | 5 | Aspect-ratio heuristic, not medical-grade |
| Razorpay and WhatsApp | DISABLED | webhook | 7 | Routes answer 404 until the sandbox test passes |
| Face recognition, re-ID | NOT_FEASIBLE | — | — | Out of policy |
| Per-employee efficiency score | NOT_FEASIBLE | — | — | Out of policy; removed (it returned random numbers) |
| Shoplifting intent / concealment / sweethearting | NOT_FEASIBLE | — | — | Out of policy as an automated verdict; removed |

## What was fake before Phase 0, and what happened to it

| Problem | Where | Outcome |
| :--- | :--- | :--- |
| Random worker headcounts and efficiency scores | `edge_core/worker_efficiency.py` | Deleted |
| Owner-watch "analysis" ran the tracker on random-noise images | `backend/app/owner_watch_routes.py` | Deleted, tables dropped |
| Stub vertical inference and market-tier catalogue | `edge_core/vertical_training/` | Stub and tiers deleted; dataset, registry and training scripts kept |
| "Accuracy benchmark" computed precision on solid-colour frames | `edge_core/benchmark.py`, `/api/reports/accuracy-benchmark` | Deleted |
| `simulate_*` request flags drew fake frames in production code | 8 endpoints | Removed; frames now come from an upload or a live snapshot |
| Empty requests produced alerts from invented defaults | cash drawer, forklift, dock, rush hour, PPE, staff filter, etc. | Inputs now required (HTTP 400) |
| Rupee "value protected", "leakage score", ₹250/₹450/₹1500 multipliers | reports, retail and industrial cockpits | Removed; money only from POS data or owner input |
| 100% shown when nothing was measured | precision, SOP pass rate, uptime | Now `null` / "No data" |
| PTZ endpoint returned `dispatched: true` without contacting a camera | `/api/clearcam/ptz-control` | Deleted |
| Contour "person" detector shipped in the agent | `edge-agent/detector.py` | Moved to `tests/fixtures/` |
| ClearCam VLM and image search sent frames to Gemini without opt-in | `backend/app/clearcam_routes.py` | Now require opt-in and write an audit entry |
| "Real camera E2E" script used a mock HTTP camera | `scripts/test_real_camera_e2e.py` | Deleted; real-camera testing is Phase 1 |

The truth gate in `tests/test_phase0_truth.py` fails the build if random number generation, `simulate_*` flags, frame generators, the test detector, Ultralytics, or fixed rupee multipliers reappear in production code.
