# Phase 5 report: owner-jobs app, design system, languages, accessibility

Date: 2026-12-25. Plan: `docs/MASTER_PLAN.md` Phase 5. Design contract: `docs/plan-v2/PHASE5_DESIGN.md`.

## Goal and gate

| Gate item | Result |
|---|---|
| 0 serious accessibility issues | **Met (machine-testable rules).** axe-core, WCAG 2.0/2.1 A and AA rules: 24 runs (11 screens × 2 sizes, plus the open phone menu and the rule editor), **0 violations of any severity**. Keyboard behaviour axe cannot see is tested separately (below). Not done: a person using TalkBack or VoiceOver. |
| 3 first-time owners finish 5 core tasks unaided (success and time recorded) | **Not met: not run.** It needs three people. The protocol and timing sheet are ready in `docs/plan-v2/USABILITY_TEST.md`. |

**Phase 5 is built and machine-tested, but its gate is not passed** until the three-person test is done.

## What changed

| Area | What the owner gets | Status |
|---|---|---|
| Navigation | Phone: bottom bar with Today, Live, Alerts, Reports, More (a sheet with Rules, Cameras & Sites, Settings, Labs, language, log out). Desktop: a sidebar with the same jobs. Old addresses still work (`/alerts` goes to `/rules`). | EXPERIMENTAL (feature `owner_app_shell`) |
| Today (new home) | A status line ("All 2 cameras are working. 2 alerts need a look."), serious alerts not yet rated (rate them in place), cameras, today against yesterday (the same numbers as Reports), latest events, a prompt when no alert channel is set up, and a plain note that detection accuracy is still being measured. All from stored data. | EXPERIMENTAL |
| Live | Every camera as a tile; nothing streams until the owner taps Watch. | EXPERIMENTAL (uses the Phase 3 live view) |
| Alerts & Clips | Cards with Details/Play and Correct/False alarm. Evidence pack and incident case moved into the details dialog. Phone filters fold behind a Filters button so events are on the first screen. Times in Indian format. | EXPERIMENTAL |
| Reports | Only the period report proven to match the event log (Phase 4). Period and date are in the address, so a report can be bookmarked. | EXPERIMENTAL |
| Labs | One page listing the unproven tools (shop, restaurant, factory, operations, live monitor, vision tools, video bridge), each marked "Not yet proven on real cameras". The report extras moved here from Reports (keyword search, leakage score, suggested checks, highlights reel, WhatsApp preview, generated summaries). Every Labs screen shows the notice. | EXPERIMENTAL |
| Settings | Reordered: alerts (labelled Telegram fields), recordings, team (labelled invite form), shop PC keys, privacy pack, security checks. Then a "Labs settings" group for the business pack, installer QR, integrations status and open-source list. | EXPERIMENTAL |
| Sign in / register | Visible labels on every field, announced errors, honest claims only. Removed: "24×7 Business Intelligence", "MFA ready", model names. | EXPERIMENTAL |
| Languages | English, Tamil and Hindi for the shell, Today, Live, Reports, Labs, sign-in/register, page headers and the camera wizard (one shared choice, kept after reload, `<html lang>` set). | Tamil/Hindi await native review |
| Visual system | Tokens in CSS variables: slate neutrals, one brand blue; amber, red and green for status only; violet for Labs. Self-hosted Noto Sans (Latin, Tamil, Devanagari). Lucide icons. Gradients, glass, 3D, shimmer, emoji icons and "Phase N" labels removed from owner screens. | — |

Also fixed while testing (both are real defects, not cosmetic):
- **Today said "No cameras yet. Add your first camera" when the camera list failed to load.** It now says "Could not check your cameras just now." and offers Try again. There is a regression test.
- **Alert send time could read 0 ms on Windows.** `time.monotonic()` ticks every ~15.6 ms there; `backend/app/channels.py` and `alerts.py` now use `time.perf_counter()`. Found by a failing pytest run (`test_telegram_gets_photo_with_rule_and_clip_as_document`).

## Tests (measured, this run)

| Test | Result |
|---|---|
| pytest (`-m "not integration"`) | **321 passed**, 1 deselected, 102 s |
| ruff (E9,F63,F7,F82,F401) | clean |
| vite build | passes |
| Playwright, all specs | **12 passed** (2.2 min) |
| `phase5-shell` › axe on core screens | 24 runs, 0 violations (`local/phase5/axe-report.json`) |
| `phase5-shell` › phone navigation | Bottom bar has 5 items, sidebar links are not reachable on a phone, Live opens with focus on the main region and title "Live · CamTrack", the More sheet keeps Tab inside for 12 presses and Escape returns focus to More, Labs screens show the notice, `/alerts` redirects to `/rules`. Passed. |
| `phase5-shell` › language | Tamil, then Hindi: navigation text and `<html lang>` change and survive a reload; the camera wizard shares the choice. Passed. |
| `phase5-shell` › Today count | 2 unrated high alerts show as "2 alerts need a look"; rating one (PATCH 200) gives "1 alert needs a look". Passed. |
| `phase5-shell` › failed camera list | The status line says it could not check; "No cameras yet." is not shown; Try again is shown. Passed. |
| `phase2-screens` sweep | 17 screens (adds /live, /rules, /labs): no crash, no server error, no NaN/undefined, no percentage without data. One reviewed exception: the fire check's written threshold "3% of the picture (configurable)" on Rules is a definition. |
| Phase 1–4 flows (regression) | All pass. In this run: camera online 9.1 s, first live picture 1.5 s, recording 13.3 s, footage playing 3.5 s; event to stand-in Telegram API 1.03 s (photo and clip). |
| Design evidence record | `local/phase5/evidence.json`, accepted by the frontend-design-direction checker. Covers loading, empty, error, partial, success and signed-out states with screenshots (`state-*.png`) and phone/desktop captures (`final-*.png`). |

Review passes run on this phase (skills named in MASTER_PLAN):
- `ui-ux-pro-max` and `frontend-design-direction` set the direction.
- `design-system` set the tokens, `dashboard-builder` shaped Today, and `make-interfaces-feel-better` did the polish (balanced headings, pressed state, no `transition: all`, 40 px minimum targets, image edges, sheet motion).
- `accessibility` fixed the focus trap and return, focus on page change, tab titles, the quiet live badge and the language attributes.
- `web-design-guidelines` added touch-action, theme-colour, `translate="no"` on the brand, autocomplete and spellcheck, Indian time formats, and the report state in the URL.
- `design-review` found 9 issues (F1–F9); 8 are fixed, and F8 (the Labs Retail screen's 3D hero) is deferred because it is a Labs screen.

## Not tested, and why

- **Usability with 3 first-time owners:** it needs three people. See `USABILITY_TEST.md`.
- **Tamil and Hindi wording:** drafted without a native speaker. The usability test includes a wording review.
- **Screen readers (TalkBack, VoiceOver):** not run. axe and the keyboard tests cover machine-checkable rules only.
- **Real phones:** layouts were checked in Chromium at 390×844, not on physical Android or iOS devices or slow networks.

## Known limits

- Only the shell, Today, Live, Reports, Labs, sign-in/register, page headers and the wizard are translated. The bodies of Alerts & Clips, Rules, Cameras & Sites and Settings are still English.
- Labs screens keep their older layouts in the new palette. The Retail Labs screen still has an isometric illustration and a red "One-Tap Panic Mode" button (design finding F8, deferred).
- The sign-in rate limit (30 a minute per address) also counts `/api/auth/me`, which every page load calls. Several staff phones behind one shop router share that budget. The E2E server raises its limit to 600 (`scripts/e2e_backend.py`); production is unchanged. Worth revisiting in a later phase.
- The old `DashboardPage.jsx` is no longer routed (Today replaced it) but is still in the repository.
- New test-only dependency: `@axe-core/playwright` 4.14.1 and `axe-core` 4.14.1, both MPL-2.0. They are dev-only and never shipped. Phase 5 runtime additions: `@fontsource-variable/noto-sans*` (OFL-1.1) and `lucide-react` 1.96.0 (ISC).

## Files

- New: `frontend/src/pages/TodayPage.jsx`, `LivePage.jsx`, `LabsPage.jsx`, `frontend/src/components/ui.jsx`, `LabsReportTools.jsx`, `frontend/src/i18n/index.jsx`, `frontend/e2e/phase5-shell.spec.js`, `docs/plan-v2/PHASE5_DESIGN.md`, `USABILITY_TEST.md`, this report.
- Rewritten: `frontend/src/App.jsx`, `index.css`, `tailwind.config.js`, `pages/OwnerReportPage.jsx`, `pages/AuthPages.jsx`.
- Restyled or reorganised: Events, Rules, Cameras & Sites, Settings, the wizard (shared language), LiveView, and the Labs screens (palette codemod).
- Backend: `channels.py`/`alerts.py` (timer), `scripts/e2e_backend.py` (test rate limit).
- Docs: `docs/DECISIONS.md` section 13, `features.yaml` (`owner_app_shell` added, `alert_rules_engine` route is now `/rules`, `owner_reports` notes the Labs move).
- Evidence (git-ignored): `local/phase5/` (screenshots, `axe-report.json`, `evidence.json`).
