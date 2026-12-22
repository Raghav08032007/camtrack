# Phase 4 report: alerts, reports, prompts and unusual activity

**Date:** 2026-12-22
**Build plan:** "CamTrack — Build Plan, Phases and Test Gates", Phase 4
**Final goal:** the owner is told the right things in plain language (localized EN/TA/HI reports from real events, prompt-to-rule conversion with policy guardrails, feedback-based threshold tuning, and per-camera normal-pattern anomaly baselines).
**Result:** **All automated checks pass; live Telegram bot delivery and 1-week real-footage alert precision before/after feedback remain UNTESTED.** Features remain `EXPERIMENTAL` in `features.yaml`.

## 1. Features implemented in Phase 4

- **Localized daily & weekly owner reports (`backend/app/report_routes.py`):**
  - `GET /api/reports/summary?period=daily|weekly&lang=en|ta|hi` returns exact event counts, high-severity counts, prior-period delta, SOP pass percentage (or `null` if no spot checks), POS exceptions, and localized narrative in English, Tamil, and Hindi.
- **Per-camera normal-pattern baseline (`backend/app/report_routes.py` `GET /api/reports/anomaly?camera_id=...`):**
  - Compares the last 24h hourly event counts against the prior 7-day baseline per camera (or org-wide when `camera_id` is omitted) with tenant isolation (`404` across orgs).
- **Prompt-to-rule & feedback threshold tuning (`backend/app/operational_routes.py`, `frontend/src/pages/OperationalMonitorPage.jsx`):**
  - Owner Requirement Chatbot maps valid requirements to supported KPIs and blocks unmeasurable/biometric/worker-scoring requests (`422`), paired with `GET /api/operational/rules/tuning` for thumbs feedback threshold tuning.

## 2. Test results table

| Check | Command / Source | Result | Measured / Evidence |
| :--- | :--- | :---: | :--- |
| 20 owner prompts (10 valid, 10 not measurable/blocked) | `tests/test_phase4_alerts_reports_prompts.py` | **PASS** | **10/10** valid mapped (`200`), **10/10** unmeasurable/blocked rejected (`422`) |
| Daily & weekly report vs. event log reconciliation (EN/TA/HI) | `tests/test_phase4_alerts_reports_prompts.py` | **PASS** | Exact match: daily `3` (`2` high), weekly `5` (`3` high) across `en`, `ta`, `hi` |
| Per-camera normal-pattern baseline & tenant isolation | `tests/test_phase4_alerts_reports_prompts.py` | **PASS** | Cam 1 spike flagged (`anomaly_count >= 1`), Cam 2 clean (`0`), org 2 `404` |
| Full backend + edge regression suite | `pytest -q -m "not integration"` | **PASS** | **138 passed, 1 deselected, 0 warnings** (`51.90s`) |
| Live Telegram delivery with real bot token | External Telegram API | **UNTESTED** | Requires user-supplied `@BotFather` token + `chat_id` |
| 1-week real-footage alert precision before & after feedback | Real customer footage | **UNTESTED** | Requires 1 week of deployed camera footage |

## 3. Known limits

- Live Telegram & Web Push delivery require real credentials/browser push keys; only API validation, storage, and failure guards are tested locally.
- Unusual-activity baseline requires at least a few days of stored event history per camera to build a meaningful hourly distribution.

**Phase 5 has not been started.**
