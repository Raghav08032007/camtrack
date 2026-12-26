# Phase 3 report: make it reliable, add recording, live view, timeline and search

Dates: 2026-12-24. Plan: `docs/MASTER_PLAN.md`, Phase 3.

## Result

**The gate is not met yet.** The 7-day soak has not been run; it needs your OK and this PC left on, awake and on the charger for 7 days. Everything else in the phase is built and tested. The faults the plan names were run in 25-minute fault soaks. The final run (quick3) delivered **172 of 172 alerts, with 0 lost or refused**, and every recovery time was measured.

The soaks found real bugs that unit tests had missed. A heartbeat delayed by a network outage got a real alert refused. A pulled camera cable went unnoticed for 93 s. Camera outages, and the laptop's sleep, were listed as recorded footage. The minute still being recorded could not be pulled. All are fixed and covered by tests (table "Found and fixed").

| Gate item | Status |
|---|---|
| Phase 2 failures fixed or explained | Done: 7 fixed, the rest explained below (they need footage, the owner, or a later phase) |
| Valid 7-day soak, 4+ cameras, 0 lost events | **Not run.** The harness is ready. It was tested in three 25-minute fault runs (below), and it now refuses to count a run in which the PC slept or ran on battery |
| Recovery times measured | Done for simulated faults: camera unplug, camera reboot, network outage, server restart, shop PC power loss. A real router restart and a real power cut still need the site |

Everything was tested against the MediaMTX test relay looping a sample video, not a physical camera. The sample video has no people, so the soak sends timed "Test alert" events through the agent's real queue, clip and upload path. The faults are made by a TCP relay that goes silent or refuses connections, and by killing the server or the agent. Nothing here is a real-camera result.

## What was built

| Feature | What the owner gets | Status |
|---|---|---|
| Event delivery ledger | Every alert is numbered on the shop PC the moment it is detected. The server shows how many arrived, are still queued, were refused, or are lost (`/api/accuracy/delivery`). Refused uploads no longer block the queue; a wrong PC clock is corrected | EXPERIMENTAL (tested, soak below) |
| Live view in the browser | "Live" on a camera card shows the picture from the shop PC, about 4 frames a second, with no password or token in any URL | EXPERIMENTAL |
| Recording on the shop PC | Per camera, off by default. 60-second WebM segments at 5 frames a second, at most 960 px wide. Kept for the days and GB set in Settings; the oldest goes first; recording pauses below 5 GB free disk | EXPERIMENTAL |
| Footage review | The timeline shows recorded stretches. Playing one asks the shop PC for just that piece (at most 10 minutes); the server keeps it 24 hours | EXPERIMENTAL |
| Event timeline | Per camera: online/offline history, alerts as markers, recorded stretches, for a day or a chosen range | EXPERIMENTAL |
| Search | By time (with time zone), camera, type and severity, in pages; the type list shows only types that happened, with counts | EXPERIMENTAL |
| Recording settings | Settings → Recordings: keep for N days, use at most N GB. Owners and managers only, audit-logged | EXPERIMENTAL |
| Face blur on the shop PC | With the blur setting on (default), faces are blurred in alert snapshots, alert clips and live view before they leave the PC. Best effort: misses faces turned away or very small. Recordings and pulled footage are not blurred; Settings says so | EXPERIMENTAL |
| Evidence encrypted at rest | Alert snapshots, clips and pulled footage are stored encrypted with the server key and decrypted only for the shop's own users | EXPERIMENTAL |
| Soak harness | `scripts/phase3/soak.py` runs a real agent and server with N test cameras and scheduled faults, and writes a summary with the gate checks | Tool |

## Measured this phase (real numbers, test relay)

### Fault soak: three 25-minute runs, 4 test cameras

Each run used 4 cameras on the test relay, a Test alert every 30 s per camera, and one of each fault. **quick3 is the result for the final code.** quick1 ran while I changed code (the restarted server and agent loaded new code) and its harness counted some recovery times from the wrong moment. quick2 found the remaining bugs, and the laptop hibernated in the middle of it.

| | quick1 | quick2 | **quick3** |
|---|---|---|---|
| Alerts numbered by the agent / on the server / refused / lost | 180 / 179 / 1 / 0 | 122 / 122 / 0 / 0 | **172 / 172 / 0 / 0** |
| Alerts without their clip / snapshot | 0 / 0 | 1 (agent killed during the 10 s post-roll; kept and marked) / 0 | **0 / 0** |
| Camera cable pulled (link silent 120 s): server shows it offline | 92.6 s | 25.5 s | **11.3 s** |
| … back online after the link returns | 7.2 s | 31.7 s | **3.1 s** |
| Camera reboot (refuses connections 60 s): server shows it offline | 2.1 s | 1.0 s | **2.1 s** |
| … back online after it returns | 6.2 s | 25.6 s | **7.1 s** |
| Network outage 120 s (server link and cameras silent): server shows the shop PC offline | 88.9 s | 89.9 s | **90.6 s** (90 s rule) |
| … heartbeat / all cameras online / queue empty, after the network returns | 1.0 s / – / – | 1.0 / 9.3 / 24.4 s | **1.0 / 13.6 / 25.8 s** |
| Server killed for 45 s: server up / heartbeat / cameras online / queue empty, from restart | 1.1 / 1.1 / – / – | 6.1 / 7.1 / 7.2 s / not measured (hibernate) | **5.1 / 5.2 / 5.2 / 14.4 s** |
| Shop PC power loss (agent hard-killed for 60 s): heartbeat / cameras online / queue empty / recording again, from restart | 1.1 / – / – / – | 1.0 / 14.2 / 14.2 / 14.2 s | **2.1 / 2.1 / 5.2 / 9.3 s** |
| Recording coverage of quiet 3-minute windows | not measured | not valid (gaps listed as recorded, bug 7) | **100% in all 13 camera-windows (2–4 per camera)** |
| Final drain at the end of the run | 12.1 s | 36.3 s | **18.1 s** |
| Agent memory (sum of its processes, outside the power-loss fault) | 301–610 MB | 341–902 MB | **370–742 MB, ending at 532 MB; no upward trend** |
| Agent CPU, mean | 154% of one core | 226% (hibernate) | **163% of one core** |
| PC paused (sleep) / on battery | – | 2 pauses, longest 48 min / not recorded | **0 / 0 of 50 samples** |

"–" means the quick1 harness measured it from a different moment, so the figure is not comparable. During the 60-second power loss the server never showed the cameras offline: it waits 90 s without a heartbeat, on purpose, so short outages do not send an alert. The memory figures come from 25-minute runs; only the 7-day soak can show a slow leak.

### Other measurements

| What | Result | Conditions |
|---|---|---|
| Camera added → reported online | 8.0–10.4 s | Browser E2E, real agent process, test relay |
| Live clicked → first picture | 2.3–2.5 s (4 recorded runs); 7.2–7.8 s before the fixes | Browser E2E through the agent |
| Live first picture, script | 0.5–2.3 s (5 cold starts); 3.4–4.2 pictures a second | Same, without a browser |
| Record clicked → first recorded stretch on the server | 11.3–20.0 s | Browser E2E; 6-second segments in the test config |
| Footage asked → playing in the browser | 1.9–3.7 s; once 28.6 s | The slow run was a full-suite run while the agent still sent the unfinished segment and the server refused it (bug 16); not seen in two later runs (1.9 s, 2.0 s) |
| Recording disk use | 5.4 KB/s per camera, about 0.45 GB a day | The relay's 640×360 sample video with little movement. Real cameras will use more |
| Face blur, per picture | 8.1 ms at 640×360, 15.7 ms at 960×540, 41.9 ms at 1080p | This laptop, measured while a soak was running |
| Alert clip encoding (VP8) | about 31 ms a picture at 960×540 | This laptop |
| Pictures FFmpeg held back after a link went silent | 16 over 16.2 s with its default threads; 1 with one thread; 2 with two | Test relay through the fault relay, a reader doing nothing else |
| Smoke soak, no faults | 32 of 32 alerts, all with clip and snapshot; drain 3.0 s | 4 minutes, 4 cameras |

## Phase 2 failures: fixed or explained

| Phase 2 item | Now |
|---|---|
| Agent clips and snapshots stored unencrypted | **Fixed.** Stored as `*.enc` with the server key, decrypted on serve and in evidence packs. The key is on the same server, so this protects a leaked disk, bucket or backup, not a fully taken-over server. Files are about a third larger |
| Encrypted bridge clips never decrypted for display | **Fixed.** Decrypted on serve; they now play |
| Event snapshots and clips not face-blurred | **Fixed (best effort).** Blurred on the shop PC before upload. A test shows the blur step runs on the snapshot and on every clip frame before upload (with a stand-in blur); how well it finds real faces is not measured |
| Camera notices: ratings not shown | **Fixed in the API** (live-run report has `notice_ratings` with precision). There is no live-run screen yet, so it is API-only |
| Old evaluation scripts with assumed timings | **Removed** (`scripts/eval_phase2_metrics.py`, `docs/phase2_metrics.json`) and their test |
| Dead `_check_zones` in the agent | **Removed** |
| Unused ring recorder (`edge_core/nvr_recorder.py`) and its `/api/clearcam/nvr-segments` endpoint | **Removed.** Replaced by the agent recorder; the endpoint now answers 404 |
| Accuracy on real footage | **Explained:** needs the site visit, a view-only DVR login typed by the owner, and labelling (Phase 2 steps) |
| Model choice per hardware (YOLOX-s too slow here) | **Explained:** needs labelled clips to compare nano and s |
| Footage measures for clearcam_nvr_hub, cloud_ai_vision, retail_pack | **Explained:** need real footage and a labelled set; no measure can be honest without it |
| Pack descriptions listing unbuilt features | Phase 5 (pack and metric work) |
| Voice notes have no text-to-speech | Later phase; the endpoint still answers 501 |
| WhatsApp | Phase 4 |
| Tamil and Hindi strings | Need a native speaker's review |
| Phase 1 open items (real DVR, router restart, Tapo, key rotation, Meta verification) | Need you or the site |

## Found and fixed

| # | Problem | Fix |
|---|---|---|
| 1 | **Anyone signed in could change retention or wipe stored footage.** `POST /api/clearcam/retention-policy` and `/enforce-retention` had no role check, and `max_bytes_override` deleted the shop's stored footage down to any size | Owners and managers only, values validated, every change audit-logged; the override is gone. Tests for an installer (403), bad values (400) and the audit entry |
| 2 | **One refused upload stopped every later alert.** The agent retried the head of its queue forever | Answers are sorted: refused for good → moved aside and counted; auth errors wait 15 s; network and server errors back off (2 … 20 s) |
| 3 | **A PC clock that was ahead got every alert refused** (no internet time after a power cut) | The server corrects event times from the PC's clock offset |
| 4 | **A heartbeat held up by a network outage made the server think the PC's clock was a minute slow, and the next real alert was refused** (soak quick1: 1 of 180 alerts) | The agent measures the offset from timed heartbeat round trips; the server trusts only round trips under 2 s; an alert whose time still lands in the future is kept at its arrival time and marked, never refused. quick2 and quick3: 0 refused |
| 5 | **A pulled camera cable showed as offline after 92.6 s** (quick1), then 25.5 s (quick2) | Shorter OpenCV limits; one decoder thread (FFmpeg held back 16 pictures and released them over 16 s after the link went silent); offline when fewer than 2 pictures arrived in 10 s. quick3: offline seen after 11.3 s |
| 6 | **A camera that came back waited up to 32 s to be used** (retry wait doubled to 30 s) | Retried at least every 8 s; quick3: back 3.1 s after the camera returned |
| 7 | **Outages were listed as recorded.** The open segment was closed by the next picture, so a 2-minute camera outage, and 35 minutes with the laptop asleep, showed as recorded footage on the timeline (soak quick2) | A gap of more than 3 s ends the segment at the last picture; a silent camera's segment is finished within seconds. Two new tests |
| 8 | **Live view showed a stale picture as LIVE, and the first picture took 7.2–7.8 s** | Old frames are dropped when nobody watches; 2-second command poll; fixed-rate relay. First picture 2.3–2.5 s in the browser |
| 9 | **The old MJPEG live stream put the login token in the URL**, fell further behind over time, and opened a camera session per viewer | Polling for the newest JPEG with the login header; one reader per camera |
| 10 | **Search read dates as UTC**, so an owner in India searched 5½ hours off | Times must carry a time zone; times without one are refused |
| 11 | **Two CamTrack boxes at one site would both run the same typed-in camera** | Each camera is run by exactly one box |
| 12 | **Evidence packs hashed a drawn "No snapshot" picture into the chain-of-custody record**, and always called the clip `.mp4` | Only saved files go in; the clip is named by its format; the custody record says when no snapshot was saved |
| 13 | **Encrypted bridge clips were served still encrypted** (they could not play) | Decrypted on serve |
| 14 | **The Settings screen said recording uses "about 7 GB a day"**, a figure I wrote without measuring | Replaced with the soak's measured figure, labelled as a test video |
| 15 | **The laptop hibernated in the middle of soak quick2.** It was unplugged; on battery the screen turns off after 3 minutes, which starts Modern Standby, and the soak's "system required" request did not stop it | The soak also keeps the screen on while it runs, records charger status and pauses, refuses a run of a day or more on battery, and does not count a 7-day run that slept. quick2 still lost 0 alerts across the 48 minutes the PC spent in standby and hibernation |
| 16 | **The minute still being recorded was sent as an empty file and refused** ("Send a WebM or MP4 segment"). OpenCV writes nothing to disk until about 1 MB has built up, more than a minute of review-quality video | Segments with no WebM data are skipped and sent once finished; `STILL_RECORDING` when that was all that covered the request; refused footage uploads are logged. New test |

The soak harness had its own bugs, fixed before the numbers below: the fault relay leaked data while "silent", agent CPU was sampled as 0%, recovery times were counted from different starting points, and recording coverage was never measured because any fault on any camera excluded the window for all cameras.

## Test coverage per feature

| Feature | API and unit tests | Browser test |
|---|---|---|
| Event delivery ledger | test_phase3_delivery (20 tests: ledger, refusals, back-off, clock offset, late heartbeat, blur, encryption, evidence pack, stall), test_phase3_faultproxy | none (no screen yet; numbers via API) |
| Live view | test_live_mjpeg_stream (12 tests: polling, auth, one reader per camera, stale frame, blur on agent vs server, two boxes per site) | **phase3-live-recording**: real agent process, Live shows a picture from the agent and it updates |
| Recording and footage review | test_phase3_recording (11 tests) | **phase3-live-recording**: Record → recorded stretch on the timeline → plays in the browser |
| Timeline and search | test_phase3_search_timeline (9 tests), test_phase3_clips_retention_search | **phase3-events**: 35 alerts, paging, filters, time range, timeline markers, WebM plays, an MP4 the browser cannot play shows a download |
| Recording settings | test_phase3_clips_retention_search (role, validation, audit) | **phase3-live-recording**: set 3 days / 2 GB, saved and read back |
| Soak harness | test_phase3_faultproxy; two 25-minute runs | n/a |

## Test gate

| Check | Result |
|---|---|
| pytest (whole suite) | 269 passed, 1 deselected (the MediaMTX integration test, which has its own marker), 105 s; Phase 2 ended at 213 |
| ruff (CI rules) | passed |
| Frontend build (`vite build`) | passed |
| Playwright, all specs together | 6 passed, 0 flaky (1.6 min): Phase 1 onboarding, three Phase 2 specs, Phase 3 events and Phase 3 live view and recording |
| Migration `a6b7c8d9e0f1` | upgrade → downgrade → upgrade on a scratch SQLite database; `flask db check`: no drift. No schema change since |
| Fault soak (real agent, server and test relay) | quick3: 172 of 172 alerts, 0 lost, 0 refused, every recovery time measured (table above) |
| 7-day soak | **not run** |

**Not run:** the migrations on the local MySQL database (see "Before the next run").

## Not tested, and why

- **A physical camera or the DVR.** None is reachable from this PC: the DVR is on the site's network and needs the owner's view-only login; the Tapo is on another network.
- **The 7-day soak.** Needs your OK and the PC kept awake and on the charger for 7 days (command below). This session's attempts showed why: unplugged, the laptop went into standby 3 minutes after the screen turned off and later hibernated, twice.
- **A slow memory leak.** The agent's memory showed no upward trend in 25 minutes (370–742 MB), which cannot rule out a slow leak; the 7-day soak can.
- **A real router restart and a real power cut.** Simulated by a TCP relay and by hard-killing the agent. The real ones need the site and permission.
- **Retention and disk-full eviction over days.** Unit-tested with small files and a low cap. At 0.45 GB a day per test camera, the soak's 1 GB cap is reached after about 13 hours with 4 cameras, so only the 7-day soak exercises eviction.
- **H.264 recording, and browsers other than Chromium.** OpenCV's pip build cannot write H.264, so recordings and clips are WebM (VP8). Playback was tested only in Playwright's Chromium. Chrome, Edge, Firefox and Safari were not tested here.
- **Face blur accuracy.** Not measured: the test video has no faces. It is labelled best effort everywhere.

## Known limits

- Live view polls JPEG frames (about 4 a second). It is for checking a scene, not for smooth video.
- Recording copies are review quality (5 frames a second, at most 960 px). The DVR stays the full-quality copy.
- A shop PC is reported offline after 90 seconds without a heartbeat (`CAMERA_OFFLINE_SECONDS`), so a short outage does not alert. A camera that goes silent while the PC is connected was reported after 11.3 s; one that refuses connections, after 2.1 s.
- A camera sending fewer than one picture every 5 seconds would be reported offline (2 pictures in 10 s is the rule), and recording would split into short segments (a gap over 3 s ends a segment). CCTV streams send far more; very slow streams are not supported.
- The minute being recorded can be pulled for viewing only once it is finished (up to 60 s later).
- The shop PC must stay awake and on mains power. On a laptop, Windows suspends programs once the screen turns off on battery. The agent does not yet warn about sleep or battery (backlog).
- The server keeps live frames in memory, so it must run as one process (gunicorn, 1 worker, threads).
- Evidence encryption uses a key on the same server.
- Agent CPU: four test cameras (640×360, YOLOX-nano at 5 pictures a second, recording, alert clips) used 1.6 cores of this laptop (i5-13450HX) on average. Eight real cameras were not measured.

## Before the next run

- **Local MySQL:** run `flask db upgrade` (adds `f5a6b7c8d9e0` from Phase 2 and `a6b7c8d9e0f1` from Phase 3) before starting the server on MySQL.
- **7-day soak**, when you agree, with the PC awake and plugged in:
  `python scripts/phase3/soak.py --duration 7d --plan daily`
  It keeps Windows awake and the screen on only while it runs, refuses to start on battery, writes to `local/soak/<time>` (git-ignored), uses the test relay and about 1.6 CPU cores, and needs a few GB of free disk (F: has about 13 GB). Keep the lid open. Closing it, or choosing Sleep, suspends the run, and the summary then marks it not valid.

## Backlog found in this phase

- **Shop PC sleep and battery.** The agent should keep the PC awake while it runs and tell the owner when it is on battery or has slept. The installer guide should say: mains power, sleep off.
- **Notice ratings screen.** The live-run report's camera-notice ratings are API-only.
- **Live view smoothness.** JPEG polling gives about 4 pictures a second, enough to check a scene. A real video stream would be smoother; it was not attempted in this phase.
- **Still open from earlier phases:** the real DVR test (site visit, the owner types a view-only login); a real router restart and power cut (permission); the Tapo; FERNET key rotation `--apply` (needs your OK); a native Tamil and Hindi review; Meta Business verification; your decisions on the counting-error limit, a gate for software features, and installer partner terms.
