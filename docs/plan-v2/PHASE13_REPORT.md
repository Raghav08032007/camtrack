# Phase 13 report: pilots and launch

Date: 2026-12-26. Plan: `docs/MASTER_PLAN.md` row 13.

## Gate

| Gate (MASTER_PLAN row 13) | Status |
| :--- | :--- |
| 3–5 shops for 2+ weeks | **Not met.** No pilot shop has started. Everything a pilot needs is built and tested on test shops. |
| Accuracy and false alerts measured per shop | **Ready, not measured.** The pilot scorecard measures both per shop, per feature and per camera, from the owner's ratings. |
| Promotion decision per feature | **Ready, none made.** `scripts/pilot_promotion.py` applies the gates to the shops' reports. With no real reports, every feature stays EXPERIMENTAL. |

Needs from the owner: the pilot shops (`docs/PILOT_RUNBOOK.md`). Everything else still open before launch is collected
in `docs/LAUNCH_CHECKLIST.md`.

## What the owner gets

**Settings → Pilot programme** (owner; managers see the scorecard and answer the weekly questions):

- **Start a pilot** (14–90 days). The screen shows what the pilot records, and the button stays off until the owner
  ticks the box. The shop gets a code such as `P-3FA9C1`.
- **Scorecard**, measured from the shop's own records:
  - per feature: alerts, how many were rated, the share rated correct, and the worst camera's false alerts per day
    (shown once a camera has been online 24 hours);
  - first camera added → online, camera uptime, days CamTrack was used and by how many logins, alert delivery time.
- **Weekly questions:** how useful (1–5), would you pay (yes / maybe / no), and, only if the owner types one, a monthly
  price in ₹.
- **Download pilot report:** one JSON file with the shop code instead of the name and cameras numbered instead of
  named. It holds no footage, people, e-mail addresses, camera addresses or passwords. Comments are left out unless
  ticked. Nothing is sent anywhere.
- **End the pilot.** Starting, downloading and ending are audit-logged.

**For whoever runs the pilots:** `scripts/pilot_promotion.py` reads the shops' reports and writes a proposal (Markdown
and JSON). It refuses changed files and repeated shops. For each feature it gives the decision (PROMOTE, DEMOTE, KEEP,
NOT_ENOUGH_DATA, or OWNER_DECIDES for features that raise no alerts), and shows:
- precision with its 95% range;
- precision if every unrated alert were wrong;
- the worst camera;
- weak shops;
- setup and delivery times, uptime, use, and the owners' answers.

It never edits `features.yaml`. The rules are in `docs/PILOT_RUNBOOK.md` section 6 and `docs/DECISIONS.md` section 21.

## Tests

| Check | Result |
| :--- | :--- |
| `tests/test_phase13_pilots.py` | 28 passed |
| Scorecard numbers against hand-computed values (2 cameras, 3 features, notices, low-severity counts, an alert before the pilot and an unknown type left out; delivery p50/p95; uptime; setup minutes) | exact match |
| Five shops built through the API, their reports run through the script (2 shops not counted: one 10 days long, one 55% rated) | counted 3 of 5; precision 107/118; worst camera 0.25 false alerts/day; REAL proposed, matching the hand calculation |
| Gate boundaries (85.0% → REAL, 84.67% → BETA; exactly 5 false alerts/day passes; 70% → BETA, 69% → EXPERIMENTAL) | as the plan says |
| Demotion (60% on a BETA feature → EXPERIMENTAL; REAL without a browser test → BETA); fire/smoke stays EXPERIMENTAL with perfect numbers | as designed |
| Wilson range against published values (Newcombe 1998: 0/10 → 0–27.75%, 10/10 → 72.25–100%) | match |
| Browser test `frontend/e2e/phase13-pilot.spec.js`: start with consent → 3 alerts from the shop PC, 2 rated on Alerts & Clips → scorecard counts exactly those → weekly answers → report downloaded, checked for leaks and accepted by the script → pilot ended, audit log; axe at 390 and 1440 px | passed |
| Checking the checks: 24 bugs planted one at a time in the pilot code | first run 21 caught; the 3 misses showed weak tests, which were fixed; now 24 of 24 caught |
| Migration `c4d5e6f7a8b9` on a fresh SQLite database | upgrade, `flask db check` clean, downgrade removes the tables, upgrade again |
| Full Python suite | final run: 495 passed, 0 failed, 1 deselected (390 s). An earlier run had 494 passed and 1 failed: `test_phase12_security.py::test_sql_payloads_in_query_strings_do_not_break_or_leak` ("no such table: users") while the machine was under heavy load from another project. It has failed 2 times in full or large runs; it never failed in 6 targeted re-runs, including two under deliberate CPU load. Cause not found; listed as intermittent below |
| Lint (ruff) | all checks passed |
| Frontend build | passed (vite, 302.77 kB JS, 98.06 kB gzip) |
| Playwright, all specs | final run: 30 passed (6.3 min). The first run had 29 passed and 1 failed (Phase 11 mobile check: pilot checkboxes 20 px tall at tablet width, bug 9); fixed and re-run |

No real pilot data exists, so no accuracy figure in this report comes from a real shop.

## Bugs found and fixed

1. **A pilot length of 14.5 days was accepted.** `int()` cut it to 14. Found by the enrolment test.
2. **Use could go unrecorded for a new shop.** The "already recorded" cache was keyed by shop id, and SQLite reuses
   ids after an account is closed. It is now keyed by the pilot's random shop code.
3. **Caches outlived the app.** Process-wide pilot caches carried over to a new app instance. They are now reset when
   the app starts, and cleared for a shop when its account is closed.
4. **1 false alert on a camera online for a few seconds showed as about 32,000 a day.** Found by the browser test. The
   per-day figure is now given only after 24 hours online, which is also the gate's own minimum.
5. **Every report downloaded from the screen failed its checksum.** The browser writes 1.0 as 1. Found by the browser
   test, which runs the script on the real download. The checksum now uses number values.
6. **The scorecard table could not be scrolled with a keyboard on a phone.** Found by axe (serious). The scroll area is
   now a labelled, focusable region.
7. **`zones_and_line_cross` did not list its browser tests**, so the gate would have held it at BETA for "no
   end-to-end test" even though the zone-drawing (Phase 7) and alert-rating (Phase 2) specs pass. They are now listed.
   No other feature's evidence changed.
8. **The signage heading said "India DPDP Compliance & Signage Pack"** while the text is a draft awaiting legal review,
   and the docs pointed to a different name. It is now "Signage and staff notice".
9. **The pilot screen's checkboxes were 20 px tall at tablet width**, under the 24 px minimum target (WCAG 2.5.8).
   Found by the Phase 11 phone/tablet test in the full run. They now use the app's 44 px touch height.
10. **Three weak tests** (shown by the planted bugs): latest answer per shop, failed requests not counted as use, and the
   window of an ended pilot. Each now has a test that fails on the bug.

## features.yaml

- New `pilot_programme` (EXPERIMENTAL, `/api/pilot`, `/settings`).
- `zones_and_line_cross`: browser tests added to its evidence (item 7).
- No status changed: no feature has pilot data. 40 features.

## Not done, and why

- **Pilots.** They need 3–5 real shops, each for at least 2 weeks (`docs/PILOT_RUNBOOK.md`).
- **Promotion decisions.** None can be made until real reports exist.
- **Public accuracy report and case studies.** The proposal's tables are the accuracy report. There are no numbers to
  publish yet.
- **INR pricing.** The weekly questions collect what owners say they would pay. Setting prices is the owner's decision
  (`BILLING_PLANS`, `docs/BILLING.md`).
- **Pilot agreement.** This needs a lawyer. The runbook lists what it must cover.
- **Tamil and Hindi** for the pilot screen. It shows English, like the other Phase 11–12 settings sections.
- **Intermittent security test failure.** `test_sql_payloads_in_query_strings_do_not_break_or_leak` failed 2 times
  ("no such table: users"), both in long runs on a heavily loaded machine. It passed in the final full run and in
  6 targeted re-runs. A database-connection tracer recorded no invalidated connections in any run. The test sends no raw
  SQL, and the cause is not known. It has not been checked whether it also happens without the Phase 13 code. It stays
  open in `docs/LAUNCH_CHECKLIST.md`.
