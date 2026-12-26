# Phase 6 report: "Ask CamTrack" assistant

Date: 2026-12-25. Plan: `docs/MASTER_PLAN.md` Phase 6. Decisions: `docs/DECISIONS.md` section 14.

## Goal and gate

| Gate item | Result |
|---|---|
| 50-question test: ≥95% correct or correctly refused | **Met with the built-in engine: 50/50 (100%).** 40/40 answers correct, 10/10 refusals correct, none refused wrongly. English 34/34, Tamil 8/8, Hindi 8/8. |
| 0 invented numbers | **Met: 0** replies with a number not found in that turn's tool results or the question. The same check runs on every live reply and withholds any reply that fails it. |

**The gate is met for the built-in (offline) engine, with one caveat:** I wrote both the questions and the engine. To limit that:
- The 50 questions and their expected results were frozen before any engine code existed, and the SHA-256 is checked by the test (`8a9e9ad17c86c37c8b330eae31b5413fd26abf557b35f77d9b42165aecfb7c87`).
- I wrote a second set of 30 rephrased questions after the engine. **On its first run it scored 23/30 (77%)**, with 0 invented numbers. That is the better guide to how it handles questions it was not built around.

No local model and no cloud model has been run against the set (see "Not tested").

## What changed

| Area | What the owner gets | Status |
|---|---|---|
| Assistant panel | An "Ask" button on every signed-in page opens the assistant. On a phone it is a bottom sheet; on a desktop it is a right-hand panel. It shows suggested questions for the current page, keeps the conversation while the tab is open (cleared on sign-out) and can be used fully by keyboard. | EXPERIMENTAL (feature `owner_assistant`) |
| Answers from the shop's data | Camera status, today's/yesterday's/this week's counts by kind and camera, busiest hour, people in and out, latest events and clips, alerts that need a look, false alarms, rules on/off and how often each sent, alert channels. Each reply links to the screen its numbers came from (for example the Reports period, or the Events page for that window). | EXPERIMENTAL |
| Setup guide | "What should I do next?" reads setup progress (shop PC, camera added, cameras online, picture OK, alert channel, a rule, a test alert, rated alerts) and names the next step with a link. | EXPERIMENTAL |
| Explain this alert | A button in an alert's details opens the assistant on that alert. It explains what was detected and what the measurement means (from the metric catalogue, with its accuracy status), whether it was sent and to which channels, and which rule sent it. | EXPERIMENTAL |
| Refusals | It says it does not know, or cannot do that, instead of guessing. This covers: other shops, identifying people, sensitive traits, sales figures CamTrack does not record, predictions, dates before the records start, creating or changing rules, and unrelated topics. | EXPERIMENTAL |
| Languages | Replies in English, Tamil or Hindi, following the question's script. | EXPERIMENTAL; Tamil and Hindi not reviewed by a native speaker |
| Providers | The built-in engine is the default: no model, and nothing leaves the server. Two optional providers: a local Ollama model (stays on site), or Anthropic Claude, used only if the organisation has opted in to cloud AI. Every Claude call is audit-logged, and only text is sent, never pictures or video. If a model fails, the built-in engine answers and the reply says so. | Built-in: tested. Local model and Claude: tested only with fakes |

## Tests (measured, this run)

| Test | Result |
|---|---|
| Gate set, 50 questions (`scripts/assistant_eval.py`, built-in engine) | 50/50, 0 invented numbers, median 1.9 ms per question. Saved in `docs/plan-v2/phase6_eval.json` |
| Rephrased set, 30 questions, first run | 23/30 (English 20/26, Tamil 1/2, Hindi 2/2), 0 invented numbers |
| Rephrased set after fixing the failures by type (not one sentence at a time) | 30/30. This number is tuned, so it is not a measure of robustness |
| `tests/test_phase6_assistant.py` | 16 passed. Covers: the gate (and its SHA); the number check catching invented numbers (including Tamil digits); the API (sources and validation); one shop never seeing another's data; read-only (rule and channel counts unchanged); cloud use blocked without opt-in; a fake Claude covering the tool loop, the audit log and confirming no footage in requests; an invented number from a model being withheld; fallback when the cloud fails; a local model over a fake Ollama server; the refusals |
| `frontend/e2e/phase6-assistant.spec.js` (Playwright) | 5/5 passed:<br>• "How many events today?" matches `/api/reports/period` total (4) and the source link opens that Reports period;<br>• "Explain this alert" opens the assistant on that alert and Escape returns focus to the button;<br>• a Tamil question gets the Tamil answer with the same number;<br>• refusing to create a rule leaves `/api/alert-rules` unchanged;<br>• Tab stays inside the panel (15 presses);<br>• axe finds 0 serious or critical problems at 390×844 and 1366×900 (`local/phase6/axe-assistant.json`) |
| Full Python suite | 337 passed, 1 deselected (integration), 0 failed, in 102 s (321 before Phase 6, plus 16) |
| Lint (ruff E9,F63,F7,F82,F401 on backend, edge_core, edge-agent, scripts, tests) | All checks passed |
| Frontend build (`vite build`) | Passed |
| All Playwright specs (Phases 1–6) | 17/17 passed in 2.6 min. The first full run failed the 5 Phase 6 tests: the earlier specs used up the pairing endpoint's 10-per-5-minutes limit from the one test address. The limit is now a setting (`PAIR_MAX_PER_WINDOW`, still 10 by default); only the E2E test server raises it |

Ground truth for the gate set comes from direct database queries on a seeded shop. The seeded shop has 3 cameras (one offline, one blurred), 9 events today, 3 yesterday, 2 three days ago, three rules (one off), one Telegram channel, and a neighbouring shop with 12 events that must never show up.

## Not tested, and why

- **A real local model.** Ollama is running on this PC, but no model is pulled; a pull is several GB and needs your OK. Once one is pulled: `python scripts/assistant_eval.py --provider local` with `ASSISTANT_LOCAL_MODEL` set.
- **A real Claude model.** This needs an Anthropic account, your approval and a budget; each eval run is billed. Command: `python scripts/assistant_eval.py --provider claude`, with credentials set on the server (never pasted into chat) and the shop's cloud AI opt-in on.
- **Tamil and Hindi wording.** I drafted it without a native speaker. The Phase 5 usability test can double as that review.
- **Real shop data.** The only stored event databases on this PC hold soak test alerts, so the assistant has only been checked on the seeded shop.

## Known limits

- The built-in engine works by matching question patterns. It handles one question at a time, does not use earlier turns ("and yesterday?" is not understood), and misses phrasings it was not built for: 7 of the first 30 rephrased questions.
- The built-in engine does not understand romanised Hindi ("aaj kitne alert?"). "kal" / "कल" is read as yesterday, although it can also mean tomorrow.
- The number check confirms that each number appears in that turn's tool results, not that it is used in the right sentence. A model could still pair a real number with the wrong label. The built-in engine cannot, because it fills fixed templates.
- Strict tool schemas are not used with Claude yet. The `anthropic` SDK is not installed, and the cloud path has only run against a fake client.
- Most of each page is still in English for Tamil and Hindi users (Phase 5 limit). The assistant panel itself is translated.

## Needs from the owner

1. **Which AI provider, and the budget.**
   - Built-in only: free, private, but limited phrasing.
   - Local model: private, needs a PC with enough memory, and approval to pull a model.
   - Claude: best language handling, costs per question, needs the cloud opt-in.
2. A native Tamil and Hindi speaker to read the assistant's replies.

## Files

- Backend: `backend/app/assistant/` (`__init__.py` routes, `tools.py`, `engine.py`, `grounding.py`, `providers.py`, `service.py`), `backend/app/config.py` (`ASSISTANT_*` settings), `backend/app/__init__.py` (blueprint, rate limit).
- Frontend: `frontend/src/components/AssistantPanel.jsx`, `frontend/src/App.jsx`, `frontend/src/pages/EventsPage.jsx` (Explain this alert), `frontend/src/api.js`, `frontend/src/i18n/index.jsx` (`asst.*`), `frontend/src/index.css`.
- Evaluation: `scripts/assistant_eval.py`, `tests/fixtures/assistant_eval_v1.json`, `tests/fixtures/assistant_paraphrase_v1.json`, `docs/plan-v2/phase6_eval.json`.
- Tests: `tests/test_phase6_assistant.py`, `frontend/e2e/phase6-assistant.spec.js`.
- Test setup: `backend/app/edge_routes.py` (pairing limit readable from `PAIR_MAX_PER_WINDOW`, default unchanged), `scripts/e2e_backend.py`.
