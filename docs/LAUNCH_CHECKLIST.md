# CamTrack launch checklist

**Date:** 2026-12-26. Everything still open from Phases 1–13 before CamTrack can be sold as a product, collected from
each phase's report. Code is built and tested for all of it; what is listed here needs a person, hardware, an account
or a decision. Nothing in this list has been done unless it says so.

Status of every feature today: **none is REAL or BETA.** Every visible feature is EXPERIMENTAL until pilots measure it
(`docs/PILOT_RUNBOOK.md`, `scripts/pilot_promotion.py`).

## 1. Proof on real cameras and real shops (decides what may be promoted)

| Item | Needs | From |
| :--- | :--- | :--- |
| Real camera through the wizard, timed (goal under 10 min); wrong password, unplugged camera, covered lens | DVR site visit, the owner types the view-only login | Phase 1 |
| Tapo C200 | Its IP and "Third-Party Compatibility" turned on in the Tapo app | Phase 1 |
| Recorded clips (day/night, busy/quiet) labelled by a person; 24-hour live run with every alert rated | Site owner's written permission to record (footage stays on site); 1–2 h of labelling | Phase 2 |
| 7-day soak with 4+ cameras; real router restart and power cut | PC awake and on the charger for 7 days; site permission | Phase 3 |
| **3–5 pilot shops for 2+ weeks each**, every alert rated, weekly answers, reports collected | Pilot shops (runbook) | Phase 13 |
| Real POS export (one business day) with a counter camera set up, every listed item reviewed | A shop's POS export | Phase 9 |
| Gate footage and the guard's register for the same days; a plate reader whose weights may be used | Gate site; licence check of a reader | Phases 9, 10 |
| Face blur accuracy | Consenting footage with faces | Phases 3, 12 |
| Search precision | The owner marks real search results right or wrong for a while | Phase 10 |

## 2. Accounts and keys (the owner sets these in `.env` or Settings, never in chat)

| Item | Needs | From |
| :--- | :--- | :--- |
| Telegram alerts | Bot token from @BotFather, pasted into Settings → Telegram by the owner | Phase 4 |
| Email: alerts, confirming new owners, forgotten passwords | SMTP sender (host, port, login, from-address) with SPF and DKIM for your domain; then `sudo camtrack test-email` and one real sign-up and reset. So far tested only against a stand-in mail server | Phase 4, server kit |
| Browser push on phones | App served over HTTPS and a VAPID key | Phase 4 |
| Billing | Razorpay test keys, plans with prices and webhook secret; then `scripts/razorpay_test_mode_check.py`. Live payments need business KYC | Phase 12 |
| WhatsApp | Meta business account (the send endpoint stays DISABLED until then) | Phase 4 |
| Assistant model | Choice of provider and budget: built-in only, local model (needs OK to pull), or Claude (billed, needs cloud opt-in) | Phase 6 |

## 3. People

| Item | Needs | From |
| :--- | :--- | :--- |
| Usability test: 3 first-time owners, 5 core tasks unaided, success and time recorded | 3 people, 15 min each (`docs/plan-v2/USABILITY_TEST.md`) | Phase 5 |
| Tamil and Hindi wording (app, assistant, search words, staff notice) | Native speakers | Phases 5–11 |
| Business advisor suggestions judged useful or not | Owner or an expert, with `docs/plan-v2/PHASE8_JUDGING_SHEET.md` | Phase 8 |
| Who receives which alerts | Owner's decision | Phase 7 |
| Staff consent with real staff | A shop's staff | Phase 9 |
| Privacy text and signage checked against India's DPDP Act | A lawyer (`docs/PRIVACY.md` is a draft) | Phase 12 |
| Pilot agreement | A lawyer (what it must cover: `docs/PILOT_RUNBOOK.md` section 2) | Phase 13 |

## 4. Hardware

| Item | Needs | From |
| :--- | :--- | :--- |
| Real phones (Android Chrome, iPhone Safari): install, push, live view on mobile data | Test phones | Phase 11 |
| CamTrack Box on real hardware: name lookup, cameras per box, 10-minute setup by a person | Box hardware budget | Phase 11 |
| Other camera brands (Dahua/CP Plus, Uniview, Ezviz, Axis, Reolink) | Cameras to test | Phase 1 |

## 5. Operations (OK needed before I run them)

| Item | Needs | From |
| :--- | :--- | :--- |
| `flask db upgrade` on the local MySQL database (migrations from Phase 2 to Phase 13 not applied there) | Owner's OK | Phases 2–13 |
| A public server with https | Kit built and tested on a throwaway machine 30 Dec 2026 (`docs/SERVER.md`). Needed: a rented server, a web address, and a first install with a real certificate | Phase 11 |
| Encryption key rotation `--apply` on real data | Owner's OK | Phase 12 |
| Backups and a tested restore | Built 30 Dec 2026 (`scripts/backup.py`). Still needed on the live server: a backup folder on another disk, a copy of `FERNET_KEY` kept elsewhere, and a monthly `drill` | Phase 12 (carried forward) |
| Sign-in limits shared across several server processes; SSO (OIDC); recovery codes for two-step sign-in; OWASP ASVS L1 checklist; an external penetration test | To be built / bought | Phase 12 (carried forward) |
| Browsers other than Chromium for clip playback; screen readers (TalkBack, VoiceOver) | Devices and time | Phases 3, 5 |
| Find the cause of the intermittent failure in `test_sql_payloads_in_query_strings_do_not_break_or_leak` ("no such table: users"; 2 failures in long runs on a loaded machine, none in 6 targeted re-runs) | Investigation | Phase 13 |

## 6. Launch gate

Sell a feature as working only when `features.yaml` says REAL or BETA, set from a pilot proposal, with the full test
gate passing. Everything else is shown with its EXPERIMENTAL label (or under Labs), never hidden behind claims.
