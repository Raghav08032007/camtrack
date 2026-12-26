# CamTrack: feature ratings, competitor gaps and phase prompts

**Date:** 2026-12-23
**Status of the code when rated:** Phase 0 done, Phase 1 in progress (backend and edge agent done; setup screen and physical-camera tests pending).

---

## 1. Is everything working? (test status today)

| Check | Result | Evidence |
| :--- | :---: | :--- |
| Full backend + edge test suite | **PASS** | `pytest -m "not integration"`: 163 passed, 1 deselected (needs a live relay) |
| Lint (syntax, undefined names, unused imports) | **PASS** | `ruff check …`: no findings |
| Probe on a real RTSP server (MediaMTX, digest auth, H.264) | **PASS** | correct password: path found, 640x360 at 15.2 FPS measured; wrong password: stopped after 1 attempt; no password: "password required" |
| Agent container (Docker) | **PASS** | image builds; probe from inside the container finds the stream |
| Single-file Windows agent (`camtrack-agent.exe`) | **PASS** | runs from a clean folder; `--discover` works |
| Recovery after the stream server restarts | **PASS** | reconnected in 5.4 s, 0 frames dropped (`docs/phase1_recovery.json`) |
| 2-hour stream soak, run 1 | **NOT CLEAN** | 3.7% frames dropped, 2 reconnects, caused by heavy builds on the same PC and a relay crash (`docs/phase1_soak_2h_run1_loaded.json`). Agent recovered by itself both times |
| 2-hour stream soak, run 2 (quiet PC) | **RUNNING** | result goes into the Phase 1 report |
| Physical camera (Tapo C200 at home) | **NOT TESTED** | the PC (5 GHz) cannot reach the camera (2.4 GHz) on the home router yet |
| Hikvision DVR (DS-7108HGHI-K1) | **NOT TESTED** | it is at another site; needs a PC on that network |
| Detection accuracy on real footage | **NOT MEASURED** | Phase 2 |

**Summary:** the code is consistent and its tests pass, but **no feature has been proven on a physical camera or labelled real footage yet**. That is why no feature is above 75/100 below.

---

## 2. How each feature is rated

Every feature is scored 0–100 on six metrics, then combined with these weights. The scores are **my assessment from the code, the tests above and the competitors' public material**. They are not measurements; they will move as Phases 1–2 produce real numbers.

| Metric | Weight | What 100 means |
| :--- | ---: | :--- |
| **E2E**: works end to end | 25% | Owner can use it from the dashboard; backend, edge and UI wired; no manual steps |
| **ACC**: measured accuracy or correctness | 25% | Measured on labelled real footage and meets the plan's REAL gate (≥85% precision, ≤5 false alerts per camera per day). For non-vision features: correctness proven by tests |
| **REL**: reliability | 15% | Survives restarts, network loss and long runs; tested |
| **UX**: ease of use | 15% | A non-technical owner uses it without help, in their language |
| **SEC**: security and privacy | 10% | Tenant isolation, encryption, audit, consent; security tests passed |
| **MKT**: market parity | 10% | Matches what the leading products offer for this feature |

Rule used for ACC: nothing measured on real data = 5–15; tested only with synthetic or relay data = up to 30; real footage measured = by the result.

Products used as the market bar: Spot AI ([spot.ai](https://www.spot.ai), [pricing](https://spot.ai/pricing)), Verkada ([AI-powered search](https://www.verkada.com/blog/ai-powered-search/), [Sept 2024 launches](https://verkada.com/blog/september-2024-launches)), Coram ([coram.ai](https://www.coram.ai/weapon-detection)), Eagle Eye Networks ([LPR data sheet](https://www.een.com/wp-content/uploads/2025/09/Eagle-Eye-License-Plate-Recognition-Data-Sheet.pdf), [Smart Video Search](https://www.securityworldmarket.com/na/News/Product-News/innovative-smart-video-search-set-to-break-new-ground)) and Wobot.ai, India ([Analytics India Mag](https://analyticsindiamag.com/how-wobot-ai-is-improving-hygiene-compliance-safety-standards-with-ai/)). Their claims are vendor marketing and were not independently tested.

---

## 3. Current features and their scores

| # | Feature | E2E | ACC | REL | UX | SEC | MKT | **Score** | Market bar (what leaders offer) | Main gap |
| -: | :--- | -: | -: | -: | -: | -: | -: | -: | :--- | :--- |
| 1 | Multi-tenant login, roles, tenant isolation | 85 | 70 | 70 | 70 | 60 | 55 | **71** | SSO/SAML, per-site roles, audit | Security test gate not run; no SSO; rate limit per process |
| 2 | TOTP two-factor login | 80 | 70 | 70 | 60 | 65 | 50 | **68** | MFA + recovery codes + SSO | No recovery codes |
| 3 | Edge agent: pairing code/QR, heartbeat, offline queue, auto-reconnect, `.exe` + Docker | 80 | 65 | 70 | 55 | 75 | 55 | **68** | On-site box (Spot AI recorder, Eagle Eye bridge) | Not run on a physical camera; no box hardware |
| 4 | Camera connection: discovery, brand path library, ONVIF stream lookup, probe with plain errors, IP-change recovery | 60 | 20 | 55 | 40 | 75 | 45 | **46** | Auto-discovery and one-click add in the app | Setup screen not finished; no physical camera tested |
| 5 | Camera health: offline, dark, blurred, blocked, moved, frozen; site-offline alert | 70 | 20 | 55 | 55 | 70 | 50 | **51** | Camera health and tamper alerts | Thresholds not tuned on real cameras |
| 6 | Zones, intrusion, line crossing, in/out counting (YOLOX + ByteTrack) | 65 | 10 | 55 | 50 | 70 | 40 | **46** | People/vehicle detection, counting, loitering, occupancy | No precision/recall on real footage |
| 7 | Event clips (5 s before + 10 s after), snapshots | 70 | 30 | 50 | 55 | 70 | 45 | **52** | 24/7 recording + clips + cloud backup | No retention limits or disk-full handling; no 24/7 recording |
| 8 | ClearCam clip vault and timeline | 50 | 15 | 35 | 45 | 70 | 35 | **39** | Full video management with timeline scrubbing | Retention and floorplan held in memory |
| 9 | Event search (keywords over event data) | 55 | 10 | 50 | 50 | 70 | 20 | **40** | Plain-language **visual** search across all cameras (Verkada, Coram, Eagle Eye, Spot AI) | Searches event labels only, not the video |
| 10 | Telegram alerts, web push, thumbs up/down | 50 | 10 | 45 | 55 | 70 | 35 | **40** | Mobile app push with clip, SMS/email, alert tuning | Real Telegram bot not tested; web push not delivered |
| 11 | Owner daily report in English, Tamil, Hindi | 60 | 15 | 50 | 60 | 70 | 55 | **48** | Dashboards and reports (English-first) | Numbers not reconciled with real event logs; translations need native review |
| 12 | Owner rules, typed-sentence-to-rule, service monitor | 50 | 10 | 45 | 50 | 65 | 40 | **40** | Natural-language alerts (Verkada, Coram) | 20-prompt test not run |
| 13 | Incident cases, panic button, evidence packs | 60 | 20 | 50 | 50 | 70 | 40 | **46** | Case management and evidence sharing | Not tested on real incidents |
| 14 | POS import (CSV, Tally, Petpooja) and exception review | 55 | 10 | 45 | 45 | 70 | 50 | **42** | POS integration for loss prevention | False-flag rate not measured |
| 15 | Cloud AI (Gemini) questions about a frame, opt-in, audit-logged | 55 | 10 | 45 | 50 | 80 | 45 | **43** | Built-in vision-language search and summaries | Model ID and output quality not verified on real footage |
| 16 | Retail pack | 40 | 5 | 40 | 45 | 70 | 30 | **34** | Queue, occupancy, heat maps, loss prevention | Several checks still use owner-typed numbers |
| 17 | Restaurant pack | 35 | 5 | 40 | 45 | 70 | 35 | **33** | SOP and hygiene checklists (Wobot: 100+ checklists) | Mostly owner-typed numbers |
| 18 | Industrial / gate pack | 35 | 5 | 35 | 40 | 70 | 25 | **31** | Licence plate recognition with search (Eagle Eye, Spot AI) | Plate locator has no OCR; PPE is a colour heuristic |
| 19 | Fire/smoke hint | 40 | 5 | 35 | 50 | 70 | 20 | **33** | Mostly not offered by video leaders | Heuristic only; never a fire alarm |
| 20 | Fall hint | 40 | 5 | 35 | 50 | 70 | 20 | **33** | Mostly not offered by video leaders | Heuristic only |
| 21 | Dashboard web app (React, PWA shell) | 65 | 50 | 45 | 55 | 65 | 45 | **55** | Web + native mobile apps, live multi-camera grid | No automated browser (Playwright) tests; no native app |
| 22 | Billing (Razorpay) and WhatsApp | 15 | 0 | 20 | 30 | 60 | 20 | **19** | Self-serve subscription billing | Disabled until the sandbox test passes |

Excluded by policy (not built, by design): face recognition and cross-camera re-identification, per-employee productivity scores, shoplifting-intent or "suspicion" scoring, weapon detection.

**Overall today (simple average of the 22 rows): 44/100.** The biggest drop in every row is ACC: nothing has been measured on real footage. Phase 1 (real cameras) and Phase 2 (labelled clips) raise ACC for most rows at once.

---

## 4. What competitors offer that CamTrack does not have yet

| # | Capability | Who offers it (public material) | Our plan | Phase |
| -: | :--- | :--- | :--- | :---: |
| G1 | **Plain-language visual search** across all cameras ("man in red shirt near counter") | Verkada, Coram, Eagle Eye, Spot AI | Image-text embeddings on the edge box, search in the cloud | 9 |
| G2 | **Natural-language alerts** (type a sentence, get alerts) | Verkada, Coram | Extend typed-sentence-to-rule to visual queries | 9 |
| G3 | **Licence plate recognition with OCR and plate search** | Eagle Eye (bridge or cloud), Spot AI | Plate detector + OCR (permissive licence), plate search | 9 |
| G4 | **Clothing / vehicle colour and type search** (attributes, not identity) | Spot AI, Verkada | Attribute tags on tracked objects; no faces | 9 |
| G5 | **24/7 recording on site + timeline playback** | Spot AI recorder, Eagle Eye cloud VMS | Read playback from the existing DVR/NVR, or record on the box | 3 |
| G6 | **Live multi-camera grid** in web and mobile | All leaders | Low-latency live view through MediaMTX (WebRTC/HLS) | 3 |
| G7 | **On-site appliance** ("plug in, scan QR") | Spot AI, Eagle Eye | CamTrack Box: mini PC or Raspberry Pi image | 7 |
| G8 | **SOP / hygiene checklist library** (hairnet, gloves, cleaning) | Wobot | Checklist templates per business type; each check graded for reliability | 5 |
| G9 | **Mobile app with push** | Spot AI (iOS dashboard app), Verkada | PWA push first, native app later | 4, 10 |
| G10 | **Multi-site dashboard** | All leaders | Branch comparison, per-branch roles | 7 |
| G11 | **Open API and webhooks** | Wobot (analytics API), Eagle Eye | Public REST API + signed webhooks | 7 |
| G12 | **AI query audit and moderation** | Verkada (query moderation, admin audit) | Log and review every AI search and alert query | 9 |
| G13 | **Floor-plan map** with camera positions | Verkada (map timeline) | Manual floor plan with camera pins; no re-identification | 10 |
| G14 | **Email / SMS / WhatsApp alerts** | Common across the market (not verified per vendor here) | Add channels behind feature flags | 4, 7 |

Items competitors sell that CamTrack will **not** copy: face-based people search, cross-camera person tracking, weapon detection (excluded by policy and the build plan).

---

> **Superseded (2026-12-23):** the phase plan and phase prompts are now in [MASTER_PLAN.md](MASTER_PLAN.md). The scores and competitor gaps below still apply.

## 5. Phase prompts (paste one at a time; do not start the next until the report is accepted)

Every prompt below assumes these **shared rules**. Paste them at the top of each prompt.

```
SHARED RULES (apply to every phase)
- Repo: CamTrack (Flask + MySQL backend, React frontend, Python edge agent, edge_core).
- Never report a feature as working unless a test proves it. Synthetic frames and mocks count as unit tests only.
- Never invent or round metrics. If something fails, report it.
- Never return hardcoded, random or simulated values as detections or measurements. Simulated data only in tests,
  or in screens labelled "DEMO DATA".
- No Ultralytics/YOLOv8 code or weights (AGPL). Verify and record the licence of every dependency and model you add.
- Verify any external API or model ID in its official docs. If you cannot, make it configurable and say so.
- Never try default or guessed passwords. Camera credentials come only from the owner.
- No face recognition, cross-camera re-identification, per-employee scores, or suspicion/intent scoring.
- Every feature has a status in features.yaml. REAL needs >=85% precision, <=5 false alerts per camera per day and a
  passing end-to-end test. BETA needs >=70% precision. Otherwise EXPERIMENTAL or DISABLED.
- Keep tests green (pytest, ruff, frontend build, MySQL 8 migration up/down). Tenant isolation tests for every new endpoint.
- Deliverable: docs/PHASE<N>_REPORT.md with final goal met or not, features and status, a table of every test
  (scenario, data, result, measured numbers), what was not tested and why, known limits. Log decisions in docs/DECISIONS.md.
- Stop after the report. Do not start the next phase.
```

### Phase 1 (finish): real-camera onboarding

```
GOAL: A non-technical owner connects a real camera in under 10 minutes with a pairing code and one password.
ALREADY BUILT: pairing code/QR, edge command channel (discover/probe), ONVIF + brand path library, probe with plain
errors, health monitor, IP-change recovery, live config refresh, .exe and Docker agent.
DO:
1. Setup wizard UI (mobile-friendly, EN/TA/HI, progress bar, "Need help" panel): create site -> show code + QR ->
   wait for agent online -> Discover -> pick devices -> one username/password -> probe each -> live thumbnail,
   resolution, FPS, placement score -> name cameras -> test alert -> finish. Manual entry (IP, brand, channel, custom
   path) and USB camera options. Show AGENT_OFFLINE / WRONG_PASSWORD / UNREACHABLE / UNKNOWN_STREAM_PATH / LOW_QUALITY
   fixes in the owner's language. Tamil and Hindi strings flagged "needs native review".
2. NVR/DVR bulk add: probe channels 1..N with one password, add all that return video.
3. Playwright E2E: sign up -> add site -> pair agent (agent process started by the test) -> manual add of the
   MediaMTX relay -> preview -> test alert -> camera shows online.
4. Rotate FERNET_KEY with a re-encryption script (old key was public in git history); test it on a copy of the DB.
TEST WITH REAL DATA: Tapo C200 (home), Hikvision DVR DS-7108HGHI-K1 (office), phone RTSP app. Time the setup on a
clean PC. Router restart and camera IP change -> automatic recovery time. 2-hour stream: dropped frames, CPU, RAM.
Negative: wrong code, expired code, wrong password, unplugged camera, wrong stream path. Brands not available = UNTESTED.
```

### Phase 2: core detection and measurable metrics

```
GOAL: Core metrics are correct on real footage.
DO: person + vehicle detection and tracking (YOLOX, ByteTrack), zones, in/out counting, occupancy, peak hours, queue
length and wait time, dwell/loitering, counter staffed/unstaffed time, after-hours entry, vehicle in/out and dwell.
Build an evaluation tool: labelled clips (CVAT or similar, record the licence) -> run the real pipeline through
MediaMTX RTSP -> precision, recall, counting error, false alerts per camera per day.
DATA: at least 10 labelled clips from the owner's own cameras (Tapo, Hikvision DVR exports), including night,
crowd and occlusion. Record per metric and per camera.
PROMOTE only metrics that meet the gates. Update features.yaml with the measured numbers.
```

### Phase 3: events, clips, recording, live view and search

```
GOAL: Every important event has a playable clip; owners can watch live and scrub back in time.
DO:
1. Event clips with pre/post roll, snapshot, camera, time, type, confidence. Retention per org, storage quota,
   disk-full handling (oldest-first deletion, alert at 80%), clips survive restarts (no in-memory state).
2. Live multi-camera grid in web (WebRTC or LL-HLS through MediaMTX on the edge box, outbound only).
3. Timeline playback: (a) read recordings from the existing DVR/NVR over its documented playback interface where
   the vendor publishes it (verify per brand), or (b) optional continuous recording on the edge box with a disk budget.
4. Event timeline, filters, plain-language search over event data, evidence pack export (clip + snapshot + hash + log).
TEST: one real day of footage with known events -> every event has a playable clip; 20 search questions checked
against ground truth; fill the disk on purpose and confirm safe behaviour; live view latency measured.
```

### Phase 4: alerts, reports, typed rules, unusual activity

```
GOAL: The owner is told the right things in plain language, on the phone.
DO: Telegram and web push (actually delivered, VAPID) with snapshot and clip link; email channel; thumbs up/down
tunes per-camera thresholds; daily/weekly report in EN/TA/HI from real events only; typed sentence -> structured
rule shown for confirmation, and a clear "not measurable" answer when it cannot be measured; per-camera normal
pattern baseline for unusual-activity flags; quiet hours.
TEST: 20 owner prompts (10 valid, 10 not measurable); replay a week of real footage, alert precision before and
after feedback; report numbers match the event log exactly; a real Telegram bot and a real phone receive alerts.
```

### Phase 5: business packs, checklists and metric recommender

```
GOAL: Each business type gets the right metrics, checks and camera placement.
DO: metric catalogue with a reliability grade per metric; onboarding quiz recommending 5-8 metrics; camera-placement
check; packs for retail, restaurant and industrial/gate; SOP checklist library per pack (e.g. counter staffed at
opening, gloves/hairnet worn in kitchen zone, floor clear in aisle) where every check is backed by a measured
analyzer, never an owner-typed number; location templates (country, language, hours).
TEST: run each pack on footage from a matching real business; every enabled metric and check has a measured result.
Checks without evidence stay EXPERIMENTAL or DISABLED.
```

### Phase 6: staff roster, work summaries, POS and gate exceptions

```
GOAL: Useful staff and theft insight without unfair accusations.
DO: opt-in roster / QR check-in matched with zone presence, with consent records; per-shift summary (time at post,
away, zone time) with no efficiency score; POS CSV/Tally/Petpooja and gate-log mismatches sent to human review with
the clip; evidence packs for disputes.
TEST: one real shift vs a manual log; POS exceptions on a real day, a human confirms each flag; false-flag rate recorded.
```

### Phase 7: AI search and vehicle intelligence (gaps G1-G4, G12)

```
GOAL: Owners find any moment by typing what they remember, and gates read number plates.
DO:
1. Visual search: on the edge box, compute image-text embeddings for sampled frames and tracked-object crops with an
   openly licensed model (check licence and weights, e.g. OpenCLIP/SigLIP family; record which). Send only embeddings
   and thumbnails to the cloud (opt-in). Search with a typed sentence across cameras and time; show clips.
2. Attribute tags on tracked people/vehicles: clothing colour, vehicle colour and type. No faces, no identity.
3. Typed visual alerts: "a vehicle stopped at the gate for 5 minutes" -> rule over detections + embeddings, with
   confirmation and a "not measurable" answer when needed.
4. Licence plates: plate detector + OCR with a permissive licence (verify), Indian plate formats, plate search,
   allow/deny lists for gates.
5. Query audit: every search/alert query logged, reviewable by admins; moderation of queries about people.
TEST: 50 search questions on a week of real footage, top-5 hit rate; plate read accuracy on 200 real Indian plates
(day and night); attribute precision on labelled crops; edge CPU cost per camera.
```

### Phase 8: mobile app, multi-branch, open API and CamTrack Box (gaps G7, G9, G10, G11, G13)

```
GOAL: The owner runs every branch from the phone; partners can integrate; setup is "plug in and scan".
DO: installable PWA with reliable push (native Android app if pilots ask); live grid and clip playback on mobile data
(sub-stream, adaptive bitrate); multi-branch dashboard with per-branch roles; floor plan with camera pins and event
dots (no re-identification); public REST API + signed webhooks with scoped API keys; CamTrack Box image (mini PC or
Raspberry Pi 5) that boots into the agent and pairs by QR; Tamil/Hindi throughout, reviewed by native speakers.
TEST: Playwright mobile E2E; real Android phone on 4G: event-to-push time, live view start time, data per hour;
webhook signature verification; box: unbox -> paired -> cameras online, timed, on 2 networks; 2-hour soak with 4 streams.
```

### Phase 9: billing, privacy and security hardening

```
GOAL: Safe to charge money and to hold customers' video.
DO: Razorpay subscriptions in sandbox (verify API docs), per-camera/per-outlet plans; face blur default on exported
clips; consent and signage templates; retention settings; audit log UI; SSO (OIDC) for chains; shared rate limiting;
backups and restore; key rotation runbook; WhatsApp behind a feature flag (official Cloud API only, verify docs).
TEST: security tests (auth bypass, IDOR, injection, SSRF on camera URLs), tenant isolation, billing sandbox
end-to-end, restore from backup, penetration checklist (OWASP ASVS level 1).
```

### Phase 10: pilots and launch

```
GOAL: Proof that owners find it useful and will pay.
DO: 3-5 pilots for 4 weeks each; measure alert usefulness (thumbs up %), false alerts per camera per day, setup time,
weekly active owners, willingness to pay; public accuracy report per feature; case studies; INR pricing.
TEST: pilot numbers decide which features stay. Anything below gates is demoted, not hidden.
```

---

## 6. Unified phase plan (build plan + competitor gaps)

| Phase | Name | Build-plan source | Competitor gaps closed | Main metric raised |
| :---: | :--- | :--- | :--- | :--- |
| 1 | Real-camera onboarding | Plan Phase 1 | G7 (software side) | E2E, UX, REL of camera features |
| 2 | Detection accuracy on real footage | Plan Phase 2 | - | **ACC** of every vision feature |
| 3 | Events, recording, live view, search | Plan Phase 3 | G5, G6 | E2E, REL, MKT of clips/vault/search |
| 4 | Alerts, reports, typed rules, baseline | Plan Phase 4 | G14 (email), G9 (push) | ACC, UX of alerts/reports/rules |
| 5 | Business packs and checklists | Plan Phase 5 | G8 | E2E, ACC, MKT of packs |
| 6 | Staff roster, POS and gate exceptions | Plan Phase 6 | - | ACC of POS/incidents |
| 7 | AI search and vehicle intelligence | new | G1, G2, G3, G4, G12 | MKT of search, gate pack |
| 8 | Mobile, multi-branch, API, CamTrack Box | Plan Phase 7 (part) | G7, G9, G10, G11, G13 | UX, MKT across the product |
| 9 | Billing, privacy, security hardening | Plan Phase 7 (part) | - | SEC everywhere, billing |
| 10 | Pilots and launch | Plan Phase 8 | - | Proof for every score |

---

## 7. How to reach 100/100

A feature reaches 100 only when **all six metrics** are proven. Code alone cannot do it: ACC and part of MKT need real footage and real owners. What moves each metric to 100:

| Metric | What 100 requires | Phase(s) |
| :--- | :--- | :---: |
| E2E | Owner completes the task in the dashboard with no command line; Playwright E2E covers it | 1, 3, 8 |
| ACC | Measured on labelled real footage from several sites, meets REAL gates (>=85% precision, <=5 false alerts/camera/day); re-measured in pilots | 2, 4, 5, 7, 10 |
| REL | 7-day soak with 4+ cameras, router/camera/power-loss recovery tested, no memory growth, zero lost events | 1, 3, 8 |
| UX | First-time owner sets up in under 10 minutes unaided; Tamil/Hindi reviewed by native speakers; pilot owners rate it | 1, 8, 10 |
| SEC | Security test suite (auth bypass, IDOR, injection, SSRF) passes; key rotation done; audit log; consent and blur | 1 (key rotation), 9 |
| MKT | Every gap G1-G14 closed or consciously excluded; pilots show owners prefer it | 3, 5, 7, 8, 10 |

Some limits stay by design: features excluded by policy are never built, and heuristic features (fire/smoke, fall)
can never be promoted past EXPERIMENTAL unless a real, measured model replaces them.
