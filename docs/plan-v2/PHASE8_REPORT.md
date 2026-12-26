# Phase 8 — Business advisor and industry packs

**Date:** 25 December 2026
**Status:** Implementation and synthetic-data evaluation completed; **EXPERIMENTAL**. Goal met for the automatic parts of the gate (every data-based suggestion cites its data: 0 uncited numbers, 0 recount discrepancies); the usefulness part (≥80% judged useful) is not yet measured. The full phase gate is open until independent owner/expert usefulness review and camera-dependent tests can be completed. No production database migration or deployment made.

## Delivered

- `/suggestions` is reachable from Today, desktop navigation, mobile More and Ask. Owners/managers select one of five business profiles, goals and the view of each camera. Viewers can read only. Recommendations use stored, tenant-scoped event and delivery history; the screen separates setup advice from observations, displays values, calculation filters, time window, detection caveats and source pages. Goal selections prioritize relevant observations. Rule drafts use the existing confirmation and undo flow.
- Five packs: retail, restaurant, clinic, warehouse and factory. Each includes camera zone setup, placement checklist, metrics and measured maturity, rule preview and limitations. Applying a pack requires a matching preview token and explicit confirmation. Changed previews must be reviewed again. Opening-hours rules without configured hours, missing matching zones and existing rules are skipped; a camera-health rule can cover all configured cameras. The pack never draws zones automatically and never enables location-specific rules on unrelated cameras. Changes are audit-logged and individually undoable. Duplicate camera names must be renamed before their views can be assigned safely.
- The built-in assistant routes advice questions to the same grounded recommendation engine. No new API keys or cloud provider necessary. No frames sent outside the site by this feature.
- Database migration `d9e0f1a2b3c4_phase8_business_profile.py` is available, not applied to production MySQL.

## Automated evidence

Final measurements, 25 December 2026, after all changes below.

| Check | Result |
| --- | --- |
| Frozen five-profile fixture (sha256 `24df59b3…98fe`), 14 days ending 2026-12-24T18:30Z, seed 8 | 5 profiles; 29 suggestions, 21 data-based, 8 setup/profile; 64 evidence items |
| Citations | 0 uncited numbers, 0 data suggestions without evidence, 0 suggestions dropped by the number check |
| Independent recount of every evidence value (the eval's own queries) | 0 discrepancies |
| `must_not` topics (matched at the start of a word) | 0 |
| "Draft this rule" texts through the Phase 7 drafting flow (built-in parser) | 11/11 became drafts |
| Expected-signal recall (a proxy, not usefulness) | 25/27. Missed: retail queue peak (the seed put 12 of 16 weekend surges at 19:00 and 4 at 18:00, so the advisor reports 19:00–20:00); clinic busiest hour (31 at 11:00, 19 at 10:00, below the 80% join rule, so it reports 11:00–12:00). Fixture and threshold not changed. |
| Advisor time per shop (5 profiles, in-memory SQLite) | 20.6–116.1 ms in the final run; earlier runs 7–634 ms on the same data (the laptop was running other tests) |
| Phase 8 backend tests | 10/10: packs valid and measurable, preview/confirm/stale token/duplicate/undo, roles, profile validation, citations, uncited number dropped, tenant isolation, chat advice routing (en/ta/hi), unmeasurable-word fix, gate eval |
| Phase 6 assistant evals (offline) after the chat change | 50/50 and 30/30, 0 invented numbers (unchanged) |
| Phase 7 rule evals (offline) after the parser fix | 30/30 (audit: 840 events, 886 sent, 1718 held back, 0 without a rule, 0 from undone rules) and 20/20 (unchanged) |
| Full Python suite | 364 passed, 1 deselected (integration) in 395 s |
| Ruff (E9,F63,F7,F82,F401) | Passed |
| Frontend production build | Passed |
| Playwright, all specs | 23/23 passed in 4.6 min, including the Phase 8 restaurant flow with axe at 390×844 and 1440×900 (0 serious/critical). The first full run had 22/23: the Phase 3 recording spec failed once (fixed below). |

Evaluation: `docs/plan-v2/phase8_eval.json`, `scripts/advisor_eval.py`, frozen `tests/fixtures/advisor_profiles_v1.json`.

### Gate runs, in order

| Run | Suggestions | Uncited | Recount problems | `must_not` hits | Drafts | Recall | What it showed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 31 | 0 | 1 | 3 | not checked | 25/27 | Recount bug in the eval (a 23:00–01:00 window did not wrap past midnight). Two `must_not` hits were "ppe" inside "happens" (substring matching); one was real: the clinic pack suggestion repeated the pack name "Clinic / diagnostic centre". Retail got a false "activity after closing": 20 door crossings between 21:30 and 22:00, people leaving at closing time. |
| 2 | 29 | 0 | 0 | 0 | not checked | 25/27 | After: midnight-wrapping windows; word-start matching; short pack noun; 30-minute grace either side of opening hours; "busiest time" counts people or vehicles present, not empty-counter alerts. |
| 3 | 29 | 0 | 0 | 0 | 10/11 | 25/27 | Draft check added. "Tell me if anyone enters the High-voltage bay…" was refused: the Phase 7 parser matched "age " inside "voltage". |
| 4 (final) | 29 | 0 | 0 | 0 | 11/11 | 25/27 | After the parser fix below, with the pack and suggestion changes made outside this session. |

### Bugs found and fixed in this phase

- **Phase 7 parser, unmeasurable words matched as substrings.** "intruder" was refused because it contains "rude"; "High-voltage bay", "storage room" and "garage" because of "age"; "stock room" because of "stock". Now stems match at the start of a word and other words whole. Phase 7 sets re-measured unchanged.
- **Recording settings form overwrote typing.** If the saved policy arrived after the owner started typing, it replaced their values and the defaults were saved (seen once in the full Playwright run: typed 3 days / 2 GB, saved 30 / 50). The form now fills from the server once and stays disabled until loaded, the same fix as Settings in Phase 7. Before the fix the spec passed 2 of 2 runs alone (a timing race); after it, it passed in the final full run (1 of 1).
- **Drafts named the wrong place.** The counter and queue drafts said "billing counter" even where the zone is "Reception desk"; they now use the shop's own zone names.
- **Rules created during the period** no longer claim "0 matching events in the last 14 days".

## What is not established

- Owner/expert judgement of usefulness (target at least 80%): the judging sheet is ready at `docs/plan-v2/PHASE8_JUDGING_SHEET.md` and `PHASE8_JUDGING_SHEET.csv`. Synthetic expected-signal recall is not a substitute for this rating. No human rating has been made.
- Real camera detector accuracy, 7-day reliability, notification delivery, owner usability and production migration gates from earlier phases remain outstanding. There is no running local test RTSP relay; Docker Desktop API access is denied in this environment. No real customer or staff footage was collected or analysed in this phase.
- Count and timing advice is based on detections, not verified unique people, actual order fulfilment, worker performance or customer churn. Restaurant order timings and missing-order exceptions need matched POS/order timestamps and configured camera zones, plus independent validation in Phase 9. Never claim that cameras identify churn or an employee's efficiency; use aggregate queue/service metrics, staff consent and human review.
- Advisor content, the Suggestions page and pack descriptions currently use English (nav localized); a Tamil or Hindi advice question gets a Tamil/Hindi first line and English suggestions, and recommendations are deterministic over recorded data, not free-form custom video understanding. Camera view names are profile-level; multiple cameras sharing a name must be renamed. A pack only creates supported alert rules; camera zones and checklist tasks are manual and detection accuracy remains experimental.
- No new dependencies or external repositories added in this phase. The organisation row is locked during pack application on databases supporting row locks; simultaneous production MySQL requests are not load-tested. API keys are not required for the deterministic advisor. Real notification and POS integrations require authorized configuration/data.

## Files

- `backend/app/advisor.py`, `backend/app/advisor_routes.py`, `backend/app/business_packs.py`, `backend/app/assistant/service.py`, `features.yaml`
- `frontend/src/pages/SuggestionsPage.jsx`, `frontend/src/App.jsx`, `frontend/src/pages/TodayPage.jsx`, `frontend/src/api.js`, `frontend/src/i18n/index.jsx`
- `backend/app/assistant/rule_parse.py`, `backend/app/assistant/rule_draft.py` (word-boundary fix), `frontend/src/components/RecordingSettings.jsx` (form fix), `migrations/versions/d9e0f1a2b3c4_phase8_business_profile.py`, `docs/DECISIONS.md` (section 16)
- `tests/test_phase8_advisor.py`, `frontend/e2e/phase8-advisor.spec.js`, `scripts/advisor_eval.py`, `docs/plan-v2/PHASE8_JUDGING_SHEET.md`, `docs/plan-v2/phase8_eval.json`

## Next phase

Phase 9: staff, POS and gate exceptions with consent, time-linked POS exports/footage, independently measured precision, and human review. Do not promote the advisor to BETA/REAL until the relevant gates have been met.
