# Phase 2 report: test every feature on live video and measure accuracy

Dates: 2026-12-24. Plan: `docs/MASTER_PLAN.md`, Phase 2.

## Result

**The accuracy goal is not met yet.** No feature has been measured on real footage, because no real camera could be reached from here. The DVR at the test site needs a visit and the owner typing a view-only login. The Tapo camera is on another network. So every feature stays **EXPERIMENTAL**. That status comes from running the gate script on the data we have, which is none.

What Phase 2 did deliver:

- **Measuring tools**: a recorder, a replay of the agent's model, a labelling screen, a scorer and a gate script. All are tested end to end on synthetic clips and in a browser.
- **Live-run measurement in the server**: latency stamps, a camera uptime history, and an accuracy report built from the owner's 👍/👎 ratings.
- **Screen sweep**: removed every fixed status and made-up number found on the screens.
- **Bug fixes**: seven real bugs found on the way, including one that broke the Phase 1 rule on password attempts.

## What is needed from you to finish the accuracy part

1. **Site visit to the DVR shop.** The owner types a view-only DVR login into the wizard. You never send it to me. We also need the owner's permission to record, written down as who agreed and when.
2. **Record clips across day and night, busy and quiet hours.** Footage stays on the shop PC, in `local/eval`, which git ignores:
   `python scripts/phase2/record_clips.py --permission "<owner> agreed <date>; footage stays on this PC" --seconds 120 --clips 12 --every-minutes 120`
3. **Run the model, then a person labels.**
   - `python scripts/phase2/predict_clips.py`
   - Then `python scripts/phase2/label_server.py` and open http://127.0.0.1:8765.
   - Each clip has up to 30 frames to confirm, one count to check per counting line, and each event to rate.
   - A gate needs at least 50 rated events per feature, 200 confirmed objects for detection, and 10 counted clips.
4. **A 24-hour live run.** Rate every alert 👍/👎 on the Events screen. Then save `GET /api/accuracy/live-run?start=<run start>` to a file.
5. **Then score and gate:**
   - `python scripts/phase2/score.py`
   - `python scripts/phase2/gates.py --live-run <file> --e2e <playwright json>`
   - Add `--apply` to write the statuses.
6. **Decisions only you can make:**
   - **Counting-error limit for REAL.** Proposal: at most 10% relative error. Until you decide, counting features are held at BETA.
   - **A gate for software features** such as sign-in and reports. Proposal: BETA when their E2E test passes.
   - **Installer partner terms.** I removed the "20% recurring partner commission" text, because nothing tracks or pays it.

## Measured this phase (real numbers)

| What | Result | Conditions |
|---|---|---|
| Detector time per frame, YOLOX-s | median 232.7 ms, p95 315.3 ms | This laptop (i5-13450HX, 2 threads); 50 frames of the 640×360 test-pattern clip |
| Detector time per frame, YOLOX-nano | median 23.9 ms, p95 32.5 ms | Same |
| Camera online after "Add cameras" | 6.5 s, and 9.2 s in a second run | Browser E2E, MediaMTX test relay (not a physical camera) |
| Browser suite | 4 of 4 passed together in 66 s | Onboarding 28.6 s, alert review 3.5 s, labelling 2.4 s, screen sweep 18.7 s |

These are **speed numbers only, not accuracy**. The test-pattern clip contains no people. The agent config on this PC uses **YOLOX-s**, which takes more than the 200 ms per frame needed for 5 frames a second on even one camera. An 8-channel DVR at 5 frames a second needs 40 frames a second. Compare nano and s on the same labelled clips (`predict_clips.py --model ...`) before choosing, because s may find small or distant people better.

## Accuracy per feature

| Feature | How it is judged | Measured | Status |
|---|---|---|---|
| zones_and_line_cross | intrusion, after-hours and loitering events; counting error; person boxes | no confirmed labels (0 of 50 events) | EXPERIMENTAL |
| events_and_clips | every alert an owner gets; live-run false alerts | no confirmed labels | EXPERIMENTAL |
| operational_service_monitor | queue surge, walk-away and unstaffed-counter events | no confirmed labels | EXPERIMENTAL |
| industrial_gate_pack | vehicle gate entry and dwell events; vehicle boxes | no confirmed labels | EXPERIMENTAL |
| fall_hint_assistive | fall events | no confirmed labels | EXPERIMENTAL |
| fire_smoke_heuristic | fire and smoke events | no confirmed labels | EXPERIMENTAL |
| clearcam_nvr_hub, cloud_ai_vision, retail_pack | picture-based, but no footage measure in the tools yet | not measurable yet (Phase 3 to define a measure) | EXPERIMENTAL |
| 10 software features | no accuracy gate in the plan (your decision above) | n/a | EXPERIMENTAL |

The current (empty) scores are in `docs/plan-v2/phase2_accuracy.json`. No public benchmark was added. One would need a licence that allows commercial use plus a person to label it. If one is added, it is reported separately and never changes a status.

## Test coverage per feature

| Feature | API and unit tests | Browser test |
|---|---|---|
| multi_tenant_auth_rbac | test_phase9_rbac_cases | sign-up in every browser test |
| mfa_totp | test_phase10a_mfa_fire_forecast (5 MFA tests) | none |
| edge_agent_ingest | test_edge_and_events, test_phase1_pairing_and_onboarding, test_phase1_onboarding_api, test_phase2_live_run | phase1-onboarding (a real agent process) |
| camera_connection_wizard | test_phase1_camera_connection, test_phase1_onboarding_api | phase1-onboarding |
| zones_and_line_cross | test_edge_and_events, test_phase2_tools (replay through the real analyzers) | screen sweep only |
| events_and_clips | test_phase2_nonblocking_clips_and_e2e, test_phase2_live_run | **phase2-alert-review**: alerts reach the Events screen, 👍/👎 there feed the live-run report (clip playback not covered) |
| alerts_telegram_webpush | test_phase5_integrations, test_phase2_live_run | screen sweep |
| operational_service_monitor | test_operational_monitor | screen sweep |
| All other screens | their listed tests in features.yaml | **phase2-screens**: every screen opens for a new shop with no crash, no server error, no NaN/undefined, no percentage without data |

The plan asks for every feature to be tested end to end **on live video from the owner's cameras**. That part is not done for any feature yet; it waits on the site visit above.

## Tools built

| Tool | What it does |
|---|---|
| `scripts/phase2/record_clips.py` | Records clips from the shop's cameras onto this PC. Refuses customer footage without written permission, and refuses any folder git could commit. Never prints camera passwords. |
| `scripts/phase2/predict_clips.py` | Runs the agent's own model file, threshold, sampling, zones and analyzers over each clip, with the recording time as the clock. |
| `scripts/phase2/label_server.py` + `label_ui.html` | Labelling screen on 127.0.0.1 only. Rejects other Host headers, so a web page can't read footage through it. The model pre-fills; a person confirms, deletes or draws boxes, corrects counts on a flipbook with the counting line drawn, and rates events or adds missed ones. Only confirmed items count. |
| `scripts/phase2/score.py` | Precision, recall, counting error and event precision, by source (customer, public, test relay) and by day/night. |
| `scripts/phase2/gates.py` | Recommends each status from the plan's gates, using customer footage, the reviewed live run and the browser results. `--apply` edits only the status lines. |
| `edge_core/accuracy.py` | The shared arithmetic: box matching at IoU ≥ 0.5, precision and recall, counting error, false alerts per day, percentiles, gates. |
| `GET /api/accuracy/live-run` | Per camera: alerts, 👍, 👎, unrated, precision, false alerts per day over the hours the camera was online, readiness for the gate, latency percentiles. |

## Found and fixed

| # | Problem | Fix |
|---|---|---|
| 1 | **The probe misread a slow wrong-password refusal as "the camera did not answer."** MediaMTX pauses 2 s before refusing, and many cameras throttle failed logins; the probe waited only 3 s. Worse, after that timeout it could try the next candidate port, **sending the password a second time** and breaking the Phase 1 one-attempt rule. Found when the full browser suite ran. | The probe waits up to 8 s for the reply to a login. If there is still no reply, it stops at once with a new message ("asked for a password, then did not reply…"). The message is in English, Tamil and Hindi; the Tamil and Hindi need a native speaker's review. The wizard stops probing other channels, exactly as for a wrong password. Two new tests, one with a 3.5 s refusal. |
| 2 | Zone schedules read the wall clock, so a replayed night clip would have been judged by daytime hours. | Analyzers pass the frame's own time. |
| 3 | No camera uptime history existed, so live-run hours could not be measured. The scheduler simply overwrote the status. | New `camera_status_changes` table and migration `f5a6b7c8d9e0`. All 8 places that set a status now record the change. A silent camera counts as offline from when it was last seen. |
| 4 | Camera notices (dark, blurred, moved, health) would have counted as false detections. | Reported separately. |
| 5 | `flask --app … db upgrade` on SQLite created all tables before migrating, so the migration failed. | The `flask db` detection now skips options. Verified on a scratch database: upgrade, downgrade, upgrade, and `flask db check` reports no drift. |
| 6 | An event whose `meta_json` was not an object would have crashed the new latency code. | Rejected with HTTP 400. |
| 7 | The 👍/👎 buttons had no accessible names, so screen readers announced only the emoji names. | "Correct alert" / "Wrong alert" labels, with a pressed state. |

**Screen sweep: fixed text that looked like a status or a measurement (all removed or replaced with real values)**

- "Score: 86%" security posture. Two of its checks always said PASS ("tenant isolation", "security headers"). It now shows "N of M checks pass", and the headers check reads a real response.
- A notes line now states that event snapshots and clips are not face-blurred.
- "All cameras are online", shown when the shop had no cameras.
- "Minors Face-Blur Active" in a pack description: no such feature exists.
- The "20% recurring partner commission" promise.
- From earlier in this phase:
  - Scrolling banners that claimed ruled-out features, an ISO 45001 certification, end-to-end encryption and "LIVE EDGE AI READY".
  - An "OEE: Active · 94%" tile.
  - An invented safety-audit score.
  - "120+ AI Modules" and "Zero cloud video upload".
  - A money-leakage score.
  - A voice-note "speech" file that was a 1.5 s chime (it now answers 501).
  - A kitchen hygiene score.
  - "100% rider SLA" with no data.
  - ClearCam's "E2EE" label: the server holds the key, so it now says "encrypted at rest".
- Shoplifting training classes are now marked not-feasible and never alert.

Unit tests (`test_phase2_screen_honesty.py`) and the browser sweep now fail if any of these come back. Run against the old code, the patterns catch every one.

## Test gate

| Check | Result |
|---|---|
| pytest (whole suite) | 213 passed, 1 deselected (the MediaMTX integration test, which has its own marker), 93.8 s; Phase 1 ended at 175 |
| ruff (CI rules) | passed |
| Frontend build (`vite build`) | passed, 4.6 s; only the separately loaded hls.js chunk is over 500 kB, as before |
| Playwright, all specs together | 4 passed, 0 flaky (66 s) |
| Migration `f5a6b7c8d9e0` | upgrade → downgrade → upgrade on a scratch SQLite database; `flask db check`: no drift |

**Not run:** the migration on the local MySQL database. Run `flask db upgrade` before starting the server on MySQL. It only adds a table, but the heartbeat writes to that table, so the server needs it.

## Phase 3 backlog

- **Evidence storage:**
  - Agent clips and snapshots are stored on the server unencrypted.
  - Encrypted bridge clips are never decrypted for display.
  - Event snapshots and clips are not face-blurred; only the live view is.
- **Model choice per hardware:** YOLOX-s is too slow on this laptop for 5 frames a second. Measure nano against s on labelled clips, then pick per box or lower the sample rate.
- **Footage measures** for clearcam_nvr_hub, cloud_ai_vision and retail_pack.
- **Ratings for camera notices:** the live run shows only their count; their 👍/👎 precision should be shown too.
- **Pack descriptions** list features that are not built (vehicle plate log, hygiene check, PPE compliance). Rewrite them to list only built features, in Phase 5.
- **Voice notes** have no text-to-speech engine.
- **WhatsApp** (Phase 4 in the plan): templates, a configurable Graph API version (v20.0 was retired on 2026-09-24), media and the webhook.
- **Old evaluation scripts** (`scripts/eval_phase2_metrics.py`) assume 0.2 s per frame and fixed zones. They stay only because old tests import them; use `scripts/phase2` for any claim.
- **Dead code:** `_check_zones` in `edge-agent/agent.py` is never called.
- **Translations:** a native Tamil and Hindi review of the setup strings, including the new one.
- **Still open from Phase 1:**
  - The real DVR test.
  - The router restart test (needs permission).
  - The Tapo camera.
  - FERNET key rotation `--apply` (needs your OK).
  - Meta Business verification (your action).
