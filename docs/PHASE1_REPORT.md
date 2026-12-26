# Phase 1 report: real-camera onboarding

**Date:** 2026-12-23 to 2026-12-24
**Plan:** `docs/MASTER_PLAN.md`, Phase 1. Earlier Phase 1 work (pairing codes, edge `/pair` API, first wizard) is in [PHASE1_REPORT_2026-12-21.md](PHASE1_REPORT_2026-12-21.md). **Goal:** a non-technical owner connects a real camera in under 10 minutes with a pairing code and one password.
**Result:** **Not met yet.** Everything is built and tested against fake cameras and a test relay. A real Hikvision DVR is found on a real site network and its stream answers "login required", but no real video has been received: that needs the DVR login, which the owner types. The Tapo camera's stream service is off.

## 1. Test gate

| Check | How | Result | Measured |
| :--- | :--- | :---: | :--- |
| Backend + edge test suite | `pytest -q -m "not integration"` | **PASS** | 175 passed, 1 deselected (148 s) |
| Lint (CI rules) | `ruff check --select E9,F63,F7,F82,F401` | **PASS** | 0 findings |
| Frontend build | `vite build` | **PASS** | built in 22.5 s; the only file over 500 kB is the hls.js video player, which already loads separately |
| Browser end-to-end: sign up → site → pairing code → real agent process pairs → add camera by IP → wrong password → right password → preview → add → test alert → camera online | `npx playwright test` (Playwright 1.66.1) against the test relay, with a real agent process | **PASS** | Runs 1–2 failed on test bugs (section 4). Run 3 passed in 2.8 min: the owner saw "Video OK · 640x360 · 15 FPS · Picture score 80/100"; the password never reached the browser or the agent log; camera online **75.9 s** after adding. Run 4, after the faster-online fix: passed, camera online **7.2 s** after adding, but the test server logged 3 errors ("database is locked") 50–70 s after the test ended, while the agent kept running. Run 5, after those fixes: passed in 1.3 min, camera online **9.6 s** after adding, 0 server errors. |
| Migrations on MySQL | throwaway `mysql:8.0` (8.0.46): upgrade → downgrade base → upgrade → `flask db check` | **PASS** | head `e4f5a6b7c8d9`, 21 tables, no drift |
| Owner's local database | backup, then add 6 missing columns, drop 2 leftover tables | **PASS** | `flask db check`: no drift |
| Discovery on a real site network | `agent.py --discover` and the packaged exe | **PASS** | 8 s; found Hikvision DS-7108HGHI-K1 (RTSP 554, 8 channels) and a DS-K1T343EFWX door terminal. Before today's fix: 0 devices |
| Real DVR stream answers | unauthenticated `DESCRIBE /Streaming/Channels/102` | **PASS** | 401 with Digest challenge; no credentials sent |
| Probe on the test relay | `agent.py --probe` | **PASS** | right password: path found in 3.95 s; wrong password: stopped after 1 attempt (0.36 s); no password: PASSWORD_REQUIRED |
| Reconnect after the stream dies | `stream_soak.py --restart-container` | **PASS** | back in 5.4 s, 0 frames dropped (`docs/phase1_recovery.json`) |
| 2-hour stream | `stream_soak.py --seconds 7200` on the relay | **FAIL (invalid runs)** | Run 1: 3.7% dropped while the PC was overloaded by builds. Run 2: 29.8% dropped after the laptop went to standby (11:12:47–11:42:40 UTC, Windows log); its first ~78 min read frames within 0.03% of expected with 0 reconnects |
| "Moved" health check | rendered scenes + the soak clip | **PASS with a known gap** | pans/tilts 4–10%: 18/18 caught; parked object and dimming: 12/12 ignored; camera turned to a different scene: 10/30 caught; soak clip replay: 0 false alarms (old check: 55 of 68 samples) |
| Encryption key rotation | `rotate_fernet_key.py` dry run on local data | **PASS (not applied)** | 4 camera URLs + 4 files re-encryptable, 0 errors |
| Packages | PyInstaller exe; Docker image | **PASS** | Rebuilt with the final code (exe 87.4 MB in 179 s; image in 66 s, new agent code verified inside). On the site network the exe's `--discover` found the DVR and the door terminal; the rebuilt exe runs, but its scan was done at home, where the laptop sees only the router, so it found 0 devices |

## 2. Built in Phase 1

| Feature | Status | Note |
| :--- | :--- | :--- |
| Pairing code + QR; agent pairs and runs (exe, Docker, source) | EXPERIMENTAL | tested end to end in the browser against the relay |
| Outbound-only command channel (discover/probe), payloads encrypted, wiped after use | EXPERIMENTAL | |
| Discovery: ONVIF WS-Discovery, Hikvision SADP, two-pass RTSP port scan, ARP | EXPERIMENTAL | works on a real network |
| Stream probe: brand path library, ONVIF stream lookup, stop at the first wrong password | EXPERIMENTAL | relay and fakes only |
| 6-step setup wizard in English, Tamil, Hindi | EXPERIMENTAL | Tamil/Hindi not yet reviewed by native speakers |
| Camera health: offline, dark, blocked, blurred, moved, frozen, with confirmations | EXPERIMENTAL | thresholds not tuned on real cameras |
| Stream watchdog (reconnect a trickling stream), keep-PC-awake request | EXPERIMENTAL | unit-tested |
| Fast pickup: agent loads a new camera within seconds and reports status changes at once | EXPERIMENTAL | API + unit tests, measured in the browser test |
| Site-offline alert, test alert, follow a camera's new IP by MAC/ONVIF id | EXPERIMENTAL | API tests |
| Encryption key rotation script | EXPERIMENTAL | dry run only |

Nothing in Phase 1 is promoted: the gate requires a real-camera test.

## 3. Not done, and why

The checklist for the real-camera visit is in `docs/REAL_CAMERA_TEST_CHECKLIST.md`.


| Item | Why |
| :--- | :--- |
| Real camera through the wizard, timed (goal under 10 min) | Needs the DVR login, typed by the owner |
| Wrong password, unplugged camera, cover lens, 2-hour stream on real hardware | Same |
| Router restart test | Office router; needs the site owner's permission |
| Tapo C200 | RTSP 554 / ONVIF 2020 closed on all six Tapo devices for 45 min of watching; needs its IP and Third-Party Compatibility on |
| Real Telegram delivery | No bot token configured |
| Other brands (Dahua/CP Plus, Uniview, Ezviz, Axis, Reolink) | No hardware: **UNTESTED** |
| IP-camera channels on hybrid DVRs | Numbering varies by model; only analog channels are suggested |
| LAN discovery from Docker on Windows/macOS | Not possible (host networking is Linux-only); use the exe or add by IP |
| Key rotation applied | Waiting for the owner's OK |

## 4. Found and fixed while testing

| Problem | Effect | Fix |
| :--- | :--- | :--- |
| Discovery saw 0 devices on the site network | Owner would have had to type the DVR's IP | Hikvision SADP listing + slower second scan pass for hosts that answer ARP |
| "Moved" alarm on 55 of 68 soak samples | False "camera moved" alerts | View shift measured with phase correlation, confirmed tile by tile |
| A trickling stream (≈1 frame every few seconds) never reconnected | Camera looks online but sees nothing | Stream watchdog: 3 slow windows → reconnect |
| Laptop standby during the 2-hour run | Run invalid | Agent asks Windows to stay awake; soak marks runs with gaps over 5 s as invalid |
| Wizard page missing a React import | Page crashed | Import fixed; build passes |
| App created tables itself on MySQL | Schema drift vs migrations | Tables now come only from migrations (except SQLite tests) |
| Header banner always said "Edge AI Online", "NVR Hub Active", "Watch Loop Active" | Fixed text shown as live status | Removed from the app shell |
| Playwright 1.49.1 hung on Node 24 | Browser tests could not run | Upgraded to 1.66.1 |
| Browser test, first run: clicked the header menu instead of "Add by IP address" | Test failed at step 5 (test bug, not an app bug) | Test picks that box by its text |
| Browser test, second run: waited for a "Next" button after adding; the wizard moves to the Test step by itself | Test failed at step 8 (test bug) | Test checks for the Test step |
| Camera showed online 75.9 s after adding, but the wizard says "within a minute" | Owner waits and may think it failed | Each 3-s command poll now carries a camera-list fingerprint; the agent reloads at once and reports any status change immediately. Measured after the fix: 7.2 s (run 4). |
| Run 4: test server returned 3 errors ("database is locked") while a camera's status flapped after the test | Status reports lost (SQLite test setup only; MySQL locks per row) | SQLite now lets reads run during writes (WAL) and waits up to 30 s for a lock; status reports triggered by changes are capped at one per 3 s |

## 5. Known limits

- "Moved" catches pans and tilts well but misses many "turned to a different view" cases (10/30).
- Hikvision SADP is not publicly documented; it is used only to list devices. ONVIF discovery got 0 replies on the site network.
- The keep-awake request cannot stop sleep from closing the lid or pressing the power button.
- Handling of a camera that sends "100 Continue" is proven by unit tests only; the device that showed it stopped answering.
- Browser end-to-end tests need Playwright ≥ 1.50 on Node 24 (1.49.1 hung while loading tests).
- "Online within a minute" is measured on the test relay only (7.2 s and 9.6 s); a real camera may take longer to connect.
