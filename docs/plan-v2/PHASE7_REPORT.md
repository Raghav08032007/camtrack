# Phase 7 report: rules from plain words

Date: 2026-12-25. Plan: `docs/MASTER_PLAN.md`, Phase 7. AI provider: a local Ollama model (`qwen3:4b`, Apache-2.0), as you asked, alongside the built-in engine.

## Goal and gate

| Gate item | Result |
|---|---|
| 30 plain-language requests: ≥90% become the intended rule | **Met with the built-in parser: 30/30 (100%)** on the set frozen before the drafter was written (SHA-256 `4e550e06…6dfc`). First run was 28/30; two kinds of mistake were fixed (a time phrase read as a place; "enters the store room" not found as a place). English 24/24, Tamil 3/3, Hindi 3/3. By action: create 21/21, change 5/5, delete 1/1, refuse 2/2, ask a question 1/1. With the local model: see "Local model" below. |
| 0 notifications without a matching rule | **Met: 0.** 840 synthetic events over 7 days were replayed through the real alert engine with all 21 drafted rules saved: 886 alerts sent, 1,718 held back (cool-down, quiet hours, count not reached, channel minimum), and every sent alert was re-checked against a separate re-implementation of rule matching: 0 without a matching rule, 0 other violations. Then all 21 rules were undone and the replay repeated: 0 alerts from undone rules. |

The gate is met for the built-in parser. The audit uses synthetic events, not camera footage (see "Not tested").

## What changed

| Area | What the owner gets | Status |
|---|---|---|
| Rules from plain words | Type "tell me if anyone enters the store room at night" in the Ask panel. A draft card shows the rule in plain words (what, where, when, who is told, how often), what was assumed, and any problems. Nothing is saved until you press **Save rule**. Works for new rules, changes ("only after 10 pm", "at most once an hour", "turn off the loitering watch"), and deletes. English, Tamil and Hindi requests. | EXPERIMENTAL (feature `assistant_rule_drafting`) |
| Zone on the camera picture | If the place has no zone yet ("the godown"), the card shows that camera's current picture: tap the corners, or press "Use the whole picture" (the keyboard way). The zone and the rule are saved together. With several cameras it first asks which camera shows the place. | EXPERIMENTAL |
| Asks instead of guessing | Missing opening hours: it links to Settings. A time but no target ("alert me after 10 pm"): "What should I watch for?" with choices. Something a camera cannot measure (theft, sales, moods, uniforms): it says what it can watch instead. Adding a person, phone number or email: always refused; you add people in Settings yourself. | EXPERIMENTAL |
| Keeping rules organised | Each draft is checked against your rules: duplicates, overlap with the starter rule (tick box to turn it off in the same save), overlap with other rules, no channel ready, a channel that would hold these alerts back, quiet hours (tick box to send anyway), experimental detectors. The Rules page groups rules (Security, Service, Vehicles, Camera health, Safety) and shows the same problems on each rule. | EXPERIMENTAL |
| Undo | Every change to a rule, from the Rules page or the assistant, can be undone: from the draft card right after saving, or from "Recent changes" on the Rules page. Only the latest change to a rule can be undone, so an undo never wipes a later edit. | EXPERIMENTAL |
| Each rule against its usual level | Each rule shows "Matching events, last 7 days: 3 a day, well above usual (1 a day)". A usual level is shown only after 7 days of records; before that it says there is not enough history. | EXPERIMENTAL |
| Daily summary per rule | The daily and weekly report lists, per rule, alerts sent and alerts held back (and why). | EXPERIMENTAL |
| Opening hours | Settings → opening hours (days, opens, closes). Used only by rules that say "opening hours" or "when closed". | EXPERIMENTAL |
| Local AI model | `ASSISTANT_PROVIDER=hybrid` with `ASSISTANT_LOCAL_MODEL=qwen3:4b`: the built-in engine answers first, and the model is asked only when the built-in engine does not know (or, for rules, finds nothing to watch). The model's reply must be marked `ANSWER:`; a reply that is the model's working-out is not shown. Policy refusals (other shops, identifying people, adding people to alerts) stay in code. | See "Local model" |

## Local model (qwen3:4b on this PC: RTX 3050 6 GB, Ollama)

Measured on this PC, 2026-12-25. The model was pulled with your approval; its licence (`ollama show qwen3:4b --license`) is Apache-2.0. Thinking was turned off (`think: false`). Raw results are in `local/phase6/` and `local/phase7_*.json`.

**Answering questions (Phase 6 sets).** Gate: ≥95% correct and 0 invented numbers.

| Mode | 50-question gate set | 30 rephrased | Median time |
|---|---|---|---|
| Built-in engine only | 50/50, 0 invented | 30/30 | 2–5 ms |
| Model only, first run | 33/50 (answers 23/40, refusals 10/10); 8 replies withheld by the number check | — | 30 s |
| Model only, after the `ANSWER:` fix | 32/50 (answers 22/40, refusals 10/10); English 26/34, Tamil 4/8, Hindi 2/8; 1 withheld by the number check, 9 working-out replies replaced by "don't know" | — | 38 s |
| Hybrid (built-in first, model when it doesn't know) | 50/50, 0 invented | 30/30 | 5–8 ms |

In the first model-only run, 32 of 50 replies were the model's working-out ("Okay, let's see. The user asked…"), not an answer. The grader passed 23 of them because the right number appeared somewhere in the text, so 33/50 overstates it. After the fix, no working-out reaches the owner. In hybrid mode the built-in engine answered 48 of 50 and 27 of 30 itself; the model answered 1 rephrased question (correctly). These sets therefore barely measure what the model adds.

**Drafting rules (Phase 7 sets).** Gate: ≥90%.

| Mode | 30-request gate set | 20 rephrased |
|---|---|---|
| Built-in parser only | 30/30 | 20/20 (first run 16/20) |
| Model only, first prompt | 4/30 | 4/20 |
| Model only, prompt with worked examples (tuned on the gate set) | 15/30 | 11/20 |
| Hybrid, first version (model asked whenever the parser asked a question or refused) | 29/30, audit 0 | 19/20 |
| Hybrid, final (model asked only when the parser found nothing to watch) | 30/30, audit 0 without a matching rule, 0 from undone rules | 20/20 |

Model-only drafting mostly failed by filling in things the owner never said: a Telegram channel, high severity, a schedule. The first hybrid version was worse than the parser alone, because the model replaced correct questions ("which camera shows the warehouse?") with wrong rules. The final hybrid version never overrides a built-in question or refusal. The model was not consulted for any of the 50 requests, so its value for drafting is unmeasured here. A unit test checks when it is and isn't consulted.

**Decision.** The default stays `ASSISTANT_PROVIDER=offline` (built-in only), because it works without Ollama and scores best on every set. On a shop PC that has Ollama, `hybrid` with `qwen3:4b` is safe to turn on: it scored the same as built-in on all four sets, and the model only handles questions the built-in engine cannot answer. Even then, what the model says is number-checked, and rules it drafts are shown for confirmation. Model-only (`local`) is not recommended with this model. A larger model was not tried: pulling another one needs your OK, and this laptop's GPU has 6 GB of memory (qwen3:4b uses 3.2 GB).

## Tests (measured, this run)

| Test | Result |
|---|---|
| Gate set, 30 requests, built-in parser (`scripts/rule_eval.py`) | 30/30 (first run 28/30), median 2.8 ms per request. Saved in `docs/plan-v2/phase7_eval.json` |
| Notification audit (same run) | 840 events, 886 alerts sent, 0 without a matching rule (independent check), 0 violations; after undoing all 21 rules: 865 sent, 0 from undone rules, 0 undo errors |
| Rephrased set, 20 requests written after the drafter, first run | 16/20 (missed: "ping me", "get rid of", "limit", Tamil "இரவில்"). This is the robustness number |
| Rephrased set after fixing those kinds of miss | 20/20 (tuned, so not a robustness measure) |
| Phase 6 question sets after the chat started drafting rules | 50/50 and 30/30, 0 invented numbers (built-in) |
| `tests/test_phase7_rules.py` | 16 passed (including when hybrid consults the model). Covers: the gate with the audit (and its SHA); drafts and chat change nothing; confirm needs owner or manager (installer gets 403); asking what to watch and the follow-up; refusing new people and unmeasurable requests; a zone drawn while confirming (two points, or another shop's camera, are rejected); undo for update, delete and create, and "undo the later change first"; the starter-rule fix undone; another shop cannot see, undo or target the rules; opening-hours validation and use; the baseline trend only with enough history; the daily summary per rule; the local model over a fake Ollama, its fallback when down, and new people refused whatever the model says; input validation |
| `frontend/e2e/phase7-rules.spec.js` (Playwright) | 5/5 passed:<br>• draft → nothing saved → Save → rule on the Rules page with its change marked "(assistant)" → Undo from Recent changes removes it;<br>• Undo on the draft card;<br>• "the godown" → which camera? → zone drawn by tapping, corner removed, "Use the whole picture" by keyboard → zone "Godown" and the rule saved;<br>• opening hours set in Settings are used by a "when the shop is closed" rule;<br>• axe: 0 serious or critical problems with a draft card and zone sketch open at 390×844 and 1366×900 (`local/phase7/axe_runs.json`) |
| Full Python suite | 354 passed, 1 deselected (integration), 0 failed (337 after Phase 6, plus 16 Phase 7 tests and 1 new Phase 6 test for the `ANSWER:` marker). One Phase 4 test was updated: deleting a rule now also returns `change_id` |
| Lint (ruff E9,F63,F7,F82,F401) | All checks passed |
| Frontend build (`vite build`) | Passed |
| All Playwright specs (Phases 1–7) | 22/22 passed in 3.7 min. The Phase 6 test that expected "I can't create rules" now expects a draft card, with the rule list unchanged |

Bugs the Phase 7 tests found and fixed before this report:
- The draft check crashed for a shop with no quiet hours set (the eval shop always had them).
- A model connection error outside the expected path did not fall back to the built-in parser.
- After the owner picked a camera, the picked name was read together with the place, so "the godown" reused the camera's existing zone instead of asking for a new one.
- Settings: a background refresh wiped opening-hours days the owner had just ticked (it could also wipe other unsaved fields on that form). The form now loads once and the hours are disabled until loaded.
- The first model-only run showed 32 of 50 replies were the model's working-out, not an answer (the grader passed 23 of them because the right number appeared). Replies must now be marked `ANSWER:`; working-out is not shown.

## Not tested, and why

- **Real notifications.** Telegram, email and browser push from a drafted rule were tested through the real alert engine with a fake channel. Real delivery needs your bot token, mail server and phone (still open from Phase 4).
- **Real camera events.** The audit replays synthetic events; drafted rules have not run against a real camera's detections yet (needs the DVR/Tapo test).
- **The zone sketch over a real picture.** The test cameras are unreachable addresses, so the card showed "Could not get a picture" and the zone was drawn on the blank area. It worked, but drawing over a real camera picture is untested.
- **Owners writing their own requests.** Both request sets were written by me, the same author as the parser. The Phase 5 usability test can include "set up a rule by typing it".
- **Tamil and Hindi by a native speaker.**

## Known limits

- The built-in parser matches patterns. Unusual wording fails (4 of the first 20 rephrased requests did).
- Draft summaries on the card are in English even for a Tamil or Hindi request; the buttons and labels are translated. Tamil and Hindi requests need the camera or zone name as it is written in English.
- A place name that contains a word CamTrack cannot measure ("cash drawer area") is refused.
- The shop PC's own counter threshold (60 s) still applies under a drafted "counter empty for N minutes" rule; the card warns about it.
- An undone delete brings the rule back with a new id. Alerts it sent before the delete lose their link to the rule but keep its name, so its per-rule counts restart.
- The `rule_changes` table and `organizations.opening_hours` column need `flask db upgrade` on the MySQL database (migration `c8d9e0f1a2b3`, not applied; needs your OK).

## Needs from the owner

1. **Who receives which alerts** (the plan's Phase 7 question). For example: intruder and after-hours alerts to you on Telegram at any hour; queue and counter alerts to the shop manager during opening hours; camera problems by email. The assistant will draft these but never adds a new person; you add people's channels in Settings.
2. OK to run `flask db upgrade` on the MySQL database (adds the change history and opening hours).
3. Whether to turn on the hybrid provider (built-in + local model) on the shop PC. It is safe, but on these tests it added nothing measurable, and each model answer takes 30–40 s.

## Files

- Backend: `backend/app/assistant/rule_parse.py`, `backend/app/assistant/rule_draft.py`, `backend/app/assistant/__init__.py` (draft and confirm routes), `backend/app/assistant/service.py` (chat routes rule requests to the drafter; hybrid provider), `backend/app/assistant/engine.py` (`policy_check`), `backend/app/assistant/providers.py` (`ANSWER:` marker, working-out guard, `think` off), `backend/app/rule_changes.py`, `backend/app/rule_metrics.py`, `backend/app/alert_routes.py` (change history, undo, baseline, organize), `backend/app/reports.py` (per-rule lines), `backend/app/routes.py` (opening hours), `backend/app/models.py` (`RuleChange`, `Organization.opening_hours`), `backend/app/config.py` (`ASSISTANT_LOCAL_THINK`, `ASSISTANT_LOCAL_TIMEOUT`), `migrations/versions/c8d9e0f1a2b3_phase7_rule_changes_opening_hours.py`.
- Frontend: `frontend/src/components/RuleDraftCard.jsx`, `frontend/src/components/AssistantPanel.jsx`, `frontend/src/pages/AlertsPage.jsx` (groups, usual level, problems, Recent changes), `frontend/src/pages/SettingsPage.jsx` (opening hours), `frontend/src/api.js`, `frontend/src/i18n/index.jsx` (`asst.draft.*`).
- Evaluation: `scripts/rule_eval.py`, `tests/fixtures/rule_requests_v1.json`, `tests/fixtures/rule_paraphrase_v1.json`, `docs/plan-v2/phase7_eval.json`, `scripts/assistant_eval.py` (local and hybrid providers).
- Tests: `tests/test_phase7_rules.py`, `frontend/e2e/phase7-rules.spec.js`; updated `tests/test_phase6_assistant.py`, `tests/test_phase4_rules_engine.py`, `frontend/e2e/phase6-assistant.spec.js`.
