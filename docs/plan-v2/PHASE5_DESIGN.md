# Phase 5 design contract

Checked against at the end of the phase (screenshots in `local/phase5/`, accessibility scan in `frontend/e2e/phase5-*.spec.js`).

## Who and what

- **User:** a small shop, restaurant or workshop owner in India, not technical, usually on a phone, often between other work, sometimes on a slow connection. Reads English, Tamil or Hindi.
- **The job, in order of frequency:** (1) "Is everything OK right now?" (2) "What happened, show me the clip." (3) "Tell me only about what matters." (4) "How was today / this week?" (5) set up cameras and channels, rarely.
- **Primary action on most visits:** open the latest alert that needs a look, watch its clip, mark it useful or false alarm.

## Direction

- **Tone:** calm and plain. Quiet when all is well; one clear colour when something needs the owner. A tool used every day, not a showroom: no gradients, glows, floating blobs, 3D buttons or emoji as icons (all present before this phase).
- **Memorable detail:** the **status line**. Every Today page opens with one sentence in the owner's language that says whether anything needs them ("All 4 cameras are working. 2 alerts need a look."), with a coloured bar: green all well, amber something to check, red cameras down. Everything below it explains that sentence.
- **Honesty is visible:** anything not yet proven on real cameras carries the same small **Labs** tag, and unproven tools live under **Labs**, out of the daily screens.

## Information architecture

| Owner job | Route | Contents |
|---|---|---|
| Today | `/` | Status line, cameras strip, alerts needing a look, today's counts, latest clips |
| Live | `/live` | Every camera's live picture, tap to enlarge |
| Alerts & Clips | `/events` | Search, timeline, clip, rating, alerts sent |
| Reports | `/reports` | Day / week report (matches the event log) |
| Rules | `/rules` | Alert rules, channels, delivery log, metric catalogue |
| Cameras & Sites | `/sites` | Sites, cameras, add-camera wizard, zones |
| Settings | `/settings` | Alerts and channels, recordings, users, language, account |
| Labs | `/labs` | Experimental tools: business packs, operations, vision tools, live service monitor, video bridge, assistant preview |

Phone: bottom bar with **Today, Live, Alerts, Reports, More** (More opens Rules, Cameras & Sites, Settings, Labs). Desktop (≥1024 px): left sidebar with all eight. Old routes (`/alerts`, `/monitor`, `/retail`, …) keep working.

## Tokens

- **Colour:** neutral slate background `#F8FAFC`, white surfaces, text `#0F172A`/`#334155`/`#64748B` (all ≥4.5:1 on white). Primary blue `#1D4ED8` (on white 6.7:1). Status: ok `#15803D`, attention `#B45309`, danger `#B91C1C`, info `#1D4ED8`, each with a pale background; Labs `#6D28D9`. Colour never carries meaning alone: status always has a word.
- **Type:** Noto Sans + Noto Sans Tamil + Noto Sans Devanagari (SIL OFL 1.1), self-hosted. Body 16 px on phone (15 px dense tables on desktop), line height 1.5 (1.7 for Tamil/Hindi). Headings 20/24/30 px, weight 600–700. No text under 12 px.
- **Space:** 4 px grid; page padding 16 px phone / 32 px desktop; one card level (no cards in cards).
- **Shape:** radius 8 px controls, 12 px cards; 1 px borders `#E2E8F0`; shadow only on floating layers (menus, dialogs).
- **Touch:** every control ≥44×44 px on phone; visible focus ring (2 px blue + offset) on everything focusable.
- **Motion:** 150–200 ms for state changes, none decorative; off under `prefers-reduced-motion`.

## Content states (each core screen)

| State | Required behaviour |
|---|---|
| Loading | Layout keeps its shape (skeleton or reserved space); no jump when data arrives |
| Empty | Says what is missing and offers the next step (e.g. "No cameras yet — Add camera") |
| Error | Says what failed in plain words and how to retry |
| Partial | Shows what is there and marks what is not ("no data", never a made-up 0 or %) |
| Success | Confirms in place ("Saved") and shows what changed |
| Permission | Installer / non-owner sees why a control is unavailable, not a broken button |

## Languages

English, Tamil, Hindi for the app shell, Today, Live, navigation and common controls; other screens fall back to English per string. Tamil and Hindi are machine-written and marked **needs native-speaker review** until checked by native speakers (owner to provide).

## Gate

- 3 first-time owners finish 5 core tasks unaided, success and time recorded (protocol: `USABILITY_TEST.md`). Needs 3 people from the owner.
- 0 serious or critical accessibility issues: axe-core (WCAG 2.1 A/AA rules) on every core screen at 390×844 and 1366×900, plus keyboard checks.
