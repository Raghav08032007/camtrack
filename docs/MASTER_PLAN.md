# CamTrack master plan (v2)

**Date:** 2026-12-23. Replaces sections 5–6 of `FEATURE_RATINGS_AND_ROADMAP.md` (scores and competitor gaps there still apply).
Phase reports for this plan go in `docs/plan-v2/PHASE<N>_REPORT.md` (Phase 1: `docs/PHASE1_REPORT.md`). The older `docs/PHASE2`–`PHASE6_REPORT.md` files use the previous numbering and are kept as history. Real-camera test steps: `docs/REAL_CAMERA_TEST_CHECKLIST.md`.

## 1. Master prompt

> Make CamTrack a product a non-technical shop owner can trust.
> 1. Every feature works end to end on the owner's real cameras, and its accuracy is measured on labelled real footage.
> 2. Anything that fails is fixed before new work starts.
> 3. The dashboard is redesigned with the Claude design skills and organised around what an owner wants to do, not around technical features.
> 4. An AI assistant guides the owner, turns plain-language requests into rules, watches the metrics and alerts those rules produce, sends notifications with clips, and suggests features that fit the business.
>
> Work one phase at a time. A phase ends with its test gate, a report with measured numbers and the question
> "Continue to the next phase?". The next phase starts only after the owner says continue.

## 2. Rules for every phase

- **Proof.** A feature is "working" only when an automated test proves it. Real-camera claims need a real-camera test; synthetic frames, mocks and the test relay count as unit tests only.
- **Numbers.** Measured, never invented or rounded. Failures are reported.
- **No fake data** outside tests and screens labelled "DEMO DATA".
- **Status gates.** REAL: ≥85% precision, ≤5 false alerts per camera per day and a passing end-to-end test. BETA: ≥70% precision. Everything else EXPERIMENTAL. Heuristic features (fire/smoke, fall) stay EXPERIMENTAL until a measured model replaces them.
- **Cameras.** The owner types camera passwords. Never guess or try default passwords. Record footage only with the site owner's permission, and keep it on site.
- **Dependencies and APIs.** Check every licence (no Ultralytics/AGPL). Verify external APIs and model IDs in official docs; otherwise make them configurable and say so.
- **Assistant.** Answers only from CamTrack data through tool calls, shows where every number comes from, and says when it does not know. It never creates or changes rules, or notifies new people, without the owner's confirmation. Video frames leave the site only if the organisation opts in (audit-logged).
- **Testing before moving on.** Full test suite, lint, Playwright end-to-end tests for every owner flow the phase touched, and the phase's real-data tests.
- **Commits** only when the owner asks, on a branch.

## 3. Phases

| # | Phase | Gate to continue (measured) | Needs from the owner |
| :-: | :--- | :--- | :--- |
| 1 | Real-camera onboarding *(in progress)* | Real camera connected with the wizard in under 10 min; checklist tests 1–8 recorded | DVR login typed by the owner; Tapo IP + Third-Party Compatibility; site permission |
| 2 | Test every feature on live video, measure accuracy | End-to-end test per feature passes; accuracy table from labelled real footage; statuses updated | Permission to record; 1–2 h of someone confirming labels |
| 3 | Make it work properly: fixes, recording, live view, search, reliability | Phase 2 failures fixed or explained; valid 7-day soak, 0 lost events; recovery times measured | PC left on and plugged in for 7 days |
| 4 | Metrics, rules and alerts engine | Real Telegram delivery time measured; false alerts per rule measured; reports match the event log exactly | Telegram bot token (owner creates it); email sender |
| 5 | UI/UX redesign and feature organisation (Claude skills) | 3 first-time owners finish 5 core tasks unaided (success and time recorded); 0 serious accessibility issues | 3 people for a 15-min test; Tamil/Hindi native speakers |
| 6 | Assistant 1: guide and answer from real data | 50-question test: ≥95% correct or correctly refused, 0 invented numbers | Choice of AI provider and budget |
| 7 | Assistant 2: rules, metrics, notifications and clips | 30 plain-language requests: ≥90% become the intended rule; 0 notifications without a matching rule | Who receives which alerts |
| 8 | Assistant 3: business advisor and packs | 5 business profiles: ≥80% of suggestions judged useful; every data-based suggestion cites its data | Owner or expert to judge suggestions |
| 9 | Staff, POS and gate exceptions | Exception precision measured on a real POS export + footage; consent flow end to end | Staff consent; sample POS export |
| 10 | AI search and vehicle intelligence | Search precision on labelled queries; plate-read accuracy on real gate footage | Gate footage; cloud AI cost decision |
| 11 | Mobile, multi-branch, API, CamTrack Box | Mobile E2E on real phones; branch roll-ups correct; box connects cameras in under 10 min | Test phones; box hardware budget |
| 12 | Billing, privacy, security hardening | Security suite (auth bypass, IDOR, injection, SSRF) passes; key rotation done; privacy E2E; billing E2E in test mode | Payment gateway account (business KYC); privacy policy review (India DPDP Act) |
| 13 | Pilots and launch | 3–5 shops for 2+ weeks; accuracy and false alerts measured per shop; promotion decision per feature | Pilot shops |

Old plan → new: 2→2, 3→3, 4→4 and 6–7, 5→8, 6→9, 7→10, 8→11, 9→12, 10→13. Phases 5–8 (redesign and assistant) are new.

## 4. Phase prompts

### Phase 1 — Real-camera onboarding (finish)
Run `docs/REAL_CAMERA_TEST_CHECKLIST.md` on the Hikvision DVR (owner types the login in the wizard) and on the Tapo once its stream service is on. Run the browser end-to-end test, rebuild the agent exe and Docker image, and write `PHASE1_REPORT.md` with measured numbers and every item left untested.

### Phase 2 — Test every feature on live video and measure accuracy
For every feature in `features.yaml`, write or update an end-to-end test that drives it from the dashboard (Playwright) or the API, using live video from the owner's cameras through the edge agent. With the site owner's permission, record footage locally (never uploaded), covering day and night, busy and quiet hours. Add a labelling screen: the model pre-fills boxes, counts and events, and a person confirms or corrects them; only confirmed labels count. Per feature, measure precision, recall, counting error, false alerts per camera per day (24-hour run; only alert clips need checking) and latency. A public benchmark may be added only if its licence allows, and is reported separately from customer footage. Set every status from the gates; fix quick failures and list the rest for Phase 3. Also check every screen for fixed text that looks like live status or a measurement (Phase 1 removed a header banner that always said "Edge AI Online"): show the real value or remove it.

### Phase 3 — Make it work properly
Fix every Phase 2 failure in order of owner impact. Add recording with retention and disk-full eviction, live view in the browser, an event timeline, and search by time, camera and event type. Run a 7-day soak with 4+ cameras (PC kept awake and plugged in) and test router restart, camera unplug and power loss.

### Phase 4 — Metrics, rules and alerts engine
One metric catalogue (definition, unit, source, accuracy status per metric) and one rule model (camera/zone, schedule, condition on a metric, threshold, cool-down, action). Every alert carries its clip and the rule that fired. Channels: Telegram, email and web push (WhatsApp only with a Meta business account). Dedupe, quiet hours, severity, and "useful / false alarm" feedback. Daily and weekly reports must match the event log exactly. This is the base the assistant works on.

### Phase 5 — UI/UX redesign and feature organisation
Reorganise the dashboard around owner jobs: **Today** (home), **Live**, **Alerts & Clips**, **Reports**, **Rules**, **Cameras & Sites**, **Settings**. Move unproven features into **Labs** with clear labels. Use the Claude skills:
- direction: `ui-ux-pro-max`, `frontend-design-direction`
- tokens and components: `design-system`
- the Today page: `dashboard-builder`
- polish: `make-interfaces-feel-better`
- review: `accessibility`, `frontend-a11y`, `web-design-guidelines`, then `design-review` for a final visual check

Mobile-first; English, Tamil and Hindi.

### Phase 6 — Assistant 1: guide and answer from real data
Turn the existing "Ask Your Shop" copilot (`edge_core/copilot.py`) into a chat panel on every page. It guides setup step by step (knows wizard progress and camera health), explains each alert and metric, and answers questions through tools over CamTrack's APIs (metrics, events, clips, rules, camera health). It links every number to its source, refuses when data is missing, and speaks English, Tamil and Hindi. The provider stays configurable: a local model for privacy, or a cloud model with org opt-in and audit log. Model IDs are checked in the provider's docs when the phase starts.

### Phase 7 — Assistant 2: rules, metrics, notifications and clips
The owner describes what to watch in plain words, for example "tell me if the billing counter has nobody for 5 minutes during opening hours". The assistant drafts a rule (zone drawn on a snapshot, schedule, threshold, who is notified), shows it, and saves it only after the owner confirms. It keeps rules organised (groups, duplicates, conflicts), tracks each rule's metric against a baseline, sends notifications with clips when a rule fires, and sends a daily summary. Rate limits and quiet hours apply, and every action can be undone.

### Phase 8 — Assistant 3: business advisor and packs
From the business type, the onboarding quiz and observed data, the assistant suggests features, rules, metrics and camera placement for that business, and cites the data behind each suggestion (for example "your busiest time is 6–8 pm"). It ships business packs and checklists (retail, restaurant, clinic, warehouse, factory) that the assistant can switch on after confirmation.

### Phases 9–13
Follow the scope in section 3 and the earlier roadmap (staff/POS, AI search and vehicles, mobile/multi-branch/API/box, billing/privacy/security, pilots), with the same rules and the gates in the table.

## 5. How every phase ends

1. Run the full test suite, lint, the Playwright end-to-end tests and the phase's real-data tests.
2. Write `docs/plan-v2/PHASE<N>_REPORT.md`: goal met or not, features and status, test table with measured numbers, untested items and why, known limits.
3. Update statuses in `features.yaml`.
4. Ask: "Phase N is done. Continue to Phase N+1?" and wait for the owner.
