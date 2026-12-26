# Phase 9: Staff, POS and gate exceptions

**Date:** 26 December 2026
**Status:** Built and tested on synthetic data; **EXPERIMENTAL**. **Gate not met.**

The gate has two parts:

| Gate part | Status |
| --- | --- |
| Exception precision measured on a real POS export and footage | Not measured. There is no real POS export or shop footage yet. |
| Consent flow working end to end | Works in the browser with test data. Not yet used with real staff. |

No production database change was made. Nothing is committed.

## What the owner gets

### Bill & gate checks (`/checks`)

This page is for the owner and managers only.

**Importing bills**

- Import a day of bills as a CSV file from the billing software. Common header names are recognised: bill no, bill date and time, status or type, net amount, discount.
- Dates are read day-first, in the shop's time zone.
- A line that can't be read is listed with its line number. It is never filled in with a guess.
- Cashier names are not read.
- "Check first" shows the result without saving anything.
- Importing the same bills again adds nothing.
- With several shops, the owner picks which shop the file is for. Without a choice, CamTrack uses the only shop that has a counter camera. If more than one shop has one, it asks.

**How each bill is checked**

Each bill is compared with what the counter camera recorded in the 4 minutes around the bill time. The camera's data is anonymous: queue length and people in the counter area every ~10 s, plus customer visits. A bill is listed for a look when one of these rules matches:

| Rule | Lists a bill when |
| --- | --- |
| Refund with no customer | A refund or cancelled bill, and no customer was seen |
| Drawer with no customer | The cash drawer was opened with no sale, and no customer was seen |
| Counter empty | A bill was recorded while nobody was seen behind the counter |
| Large discount | The discount is at or above the owner's limit (20% by default; a POS-only check) |

If the camera has no data for that time, the bill is marked "could not be checked", never listed.

**What each listed item shows**

- the rule that listed it;
- a sentence with the camera numbers behind it, for example "No customer was seen at the counter in the 4 minutes around the bill time (5 camera checks)";
- the cameras checked;
- a link to the footage.

The owner marks each item **Real problem** or **Nothing wrong**, with an optional note. A mark can be undone. A table shows each rule's precision, worked out from those marks only.

**POS clock check**

The import measures whether the cash register's clock is off by up to 10 minutes. For each possible correction it counts how many ordinary sales had a customer seen at the counter. If one correction clearly beats none, the page offers it. Nothing is changed unless the owner applies it. This needs at least 20 sales.

**Gate register**

- The guard's register (time, and optionally vehicle number, in/out and purpose) is compared with vehicles the gate camera saw.
- Register lines and camera sightings are paired by nearest time, within 5 minutes by default.
- A vehicle seen but not written in the register is listed.
- A register line with no vehicle seen is listed only if the gate camera was confirmed online at that time. Otherwise it is marked "could not be checked".
- Number plates are not read; that is Phase 10.

**Older import paths**

- The old `/api/pos/import` URL now runs the same check.
- Tally exports carry only the date, so Tally items are kept but marked "could not be checked".
- Petpooja items are labelled "time received, not checked against video".

### Staff & consent (`/staff`)

This page is for the owner and managers only.

**The notice**

- The notice staff read first is available in English, Tamil and Hindi, with a version number.
- The Tamil and Hindi texts are marked as awaiting a native speaker's review.

**Recording consent**

Consent is a record, not a tick box. It needs:

- how it was given: signed form, said yes in front of a witness, or on their own phone;
- the language of the notice they read.

CamTrack also stores who recorded the consent, the notice version and the time.

**Check-in and withdrawal**

- Only staff with recorded consent can check in.
- A second check-in while already checked in is refused.
- **Withdrawing consent** stops check-in and deletes all of that person's check-in records. The page asks for confirmation first, and the deletion is recorded in the audit log with the count.

**Counter cover**

"Counter cover" is how long someone was in the counter area during the shift. The camera counts people, not who they are, so cover is shown for a person only when nobody else was checked in on the same counter camera. Otherwise the page says the cover can't be split between people. There are no efficiency or work scores anywhere.

### Assistant

**What it can answer**

- "Any bill checks?" gets an answer with counts per rule. It never gives bill details or names, and it says the items are not an accusation.
- Installers and viewers are told only the owner or a manager can see bill and gate checks.

**What it refuses**

- "Is my cashier stealing?" is refused in English, Tamil and Hindi. The reply says CamTrack can't tell whether anyone stole, and points to the checks page.

## Test results (measured)

### Phase 9 tests

| Check | Result |
| --- | --- |
| Phase 9 backend tests (`tests/test_phase9_exceptions.py`) | 9/9 passed |

The 9 tests cover:

- **Parsing:** header names, day-first dates, AM/PM, the time zone, a date column joined with a time column, a fast POS clock, and errors reported with line numbers.
- **Import and rules:** the 4 rules, citations, dry run, duplicates, review, precision, the audit log with the user.
- **Access:** installer and viewer refused, managers allowed, other shops can't see the data.
- **Gate:** merged sightings, the online check, re-running after a review.
- **Consent:** given, used and withdrawn, with records deleted.
- **Shared counter:** cover not split between people.
- **Assistant:** counts and refusals in 3 languages.
- **Clock check:** finds a POS clock 3 minutes fast.
- **Site choice:** the import never guesses between shops.

Synthetic import, 10 lines:

| Result | Count |
| --- | --- |
| Lines with errors (line numbers given) | 2 |
| Bills read | 8 |
| Listed for a look (1 per rule) | 4 |
| Explained by the camera | 3 (1 of them only through a served customer's visit) |
| Could not be checked | 1 |
| Ordinary sale counted but not stored | 1 |

Clock check: for a POS clock 3 minutes fast (30 sales, 60 s window), it suggested +180 s. With the correction, 100% of sales had a customer seen at the counter; without it, 0%. After applying the correction, it suggested 0.

### Browser test (`frontend/e2e/phase9-checks.spec.js`)

Passed. The camera samples went in through the real edge-agent API.

1. The owner uploads a POS file.
2. "Check first" shows "2 bills read, 1 listed for a look, 1 matched the camera", and nothing is saved.
3. The owner imports. The refund is listed, with the reason "(3 camera checks)" and a footage link.
4. The owner marks it "Real problem" with a note. Precision shows 100%, and the API confirms the mark and the note.
5. On the staff page: the Tamil notice shows; staff are added without consent (no check-in offered); consent is recorded, then check-in, then withdrawal deletes 1 check-in record.

The accessibility scan (axe) at 390×844 and 1440×900 found 0 serious or critical issues on both pages.

### Earlier assistant evaluations (rerun after the assistant changes)

| Evaluation | Result |
| --- | --- |
| Phase 6, 50 questions | 50/50; refusals 10/10; 0 invented numbers |
| Phase 7, 30 rule requests | 30/30; 0 notifications without a matching rule; 0 from undone rules |

The Phase 7 replay sent 886 alerts and held back 1725. Yesterday's run held back 1718. The replay is dated from the day it runs, so the quiet-hours count shifts with the weekday. The gate numbers did not change.

### Full gate

| Check | Result |
| --- | --- |
| Full Python suite | 373 passed, 1 deselected (the integration test), in 626 s |
| Ruff (E9,F63,F7,F82,F401) | Passed |
| Frontend production build | Passed |
| Migration `e0f1a2b3c4d5` on a scratch SQLite file | Upgrade, downgrade and upgrade again worked; `flask db check` found no differences from the models |
| Playwright, all 24 specs | 24/24 passed in the final run (see the runs below) |

Playwright runs:

| Run | Result | What happened |
| --- | --- | --- |
| 1 | 22/24 passed (10.2 min) | Ran at the same time as the Python suite. The 2 failures (Phase 1 onboarding, Phase 3 live recording) need the test camera relay (`ct-p1-cam`, MediaMTX on 127.0.0.1:18554). That container had stopped when Docker restarted and was not brought back up. |
| 2 | 2/2 passed | After restarting only that container, the 2 failed specs alone. Times: camera online after 9.1 s, first live picture after 3.3 s, first recording on the server after 15.8 s, footage playing after 2.0 s. |
| 3 | 24/24 passed (6.0 min) | All 24 specs, with the relay up and nothing else running. |

## Bugs found and fixed in this phase

- **The old POS import made up data.** A line without a time was given the current time. A "match" was any camera event within 10 minutes, which proved nothing. Both are fixed: lines are rejected with a line number, and only real counter samples count.
- **Tally and Petpooja times were made up.** Tally items were stamped with the import time; now they use the voucher date and are marked "could not be checked". Tally amounts were read only from the voucher itself; they are now also read from its ledger lines.
- **The import used the wrong shop.** Found by the browser test: with two sites, the file went to the first site, which had no counter camera, so nothing could be checked. The import now picks the site that has the right camera, or asks.
- **"Completed" was read as "complimentary".** A word match would have made every completed sale a discount. Caught by a test before release.
- **The "Bill Time" column was read on its own.** With separate "Bill Date" and "Bill Time" columns, the time column was read alone, so no bill could be read. The two are now joined.
- **Any role could see staff and bill data.** Bill, gate and staff data were open to every logged-in role, including installers and viewers. They are now owner and manager only. Reviews record who marked them.
- **Counter cover could be split wrongly.** Cover was given to one person even when two people shared the counter camera. It is now not split.
- **The precision table failed the accessibility scan.** It scrolled sideways on a phone but keyboard users couldn't reach it. It is now a focusable, labelled region.

## Not tested, and why

- **Real precision of each rule.** This needs a real day of POS export from a shop with a counter camera set up. The owner then reviews every listed item, ideally over a week. The page's precision table is the measurement, so no extra tool is needed.
- **Detector misses.** How often a missed customer, or a customer standing outside the queue zone, wrongly lists a refund. This needs real footage.
- **Gate checks on a real gate.** This needs gate footage and the guard's register for the same days.
- **Consent with real staff.** The notice wording, the Tamil and Hindi translations, and whether "counter cover" matches a paper shift log.
- **Petpooja.** The field names are not verified against Petpooja's documentation, and the webhook needs a CamTrack login, which Petpooja can't send.

## Known limits

- All counter cameras at a site are combined. A customer at one counter explains a refund at another till, so fewer items are listed and a real problem at a second till could be missed.
- At the gate, sightings less than 60 s apart are treated as one vehicle, so two vehicles arriving together count as one. Direction (in/out) is not compared.
- The Bill & gate checks and Staff & consent pages are in English; the navigation labels and the consent notice are in English, Tamil and Hindi.
- The older Labs Operations page still has its POS box. It now points to the new pages, and its built-in sample CSV has no times, so its lines are rejected.

## Files

- **Backend:**
  - `backend/app/exceptions_check.py` (parsing, video context, rules, gate pairing, clock check)
  - `backend/app/exceptions_routes.py` (`/api/exceptions`)
  - `backend/app/staff_consent.py` (the notice in 3 languages)
  - `backend/app/ops_routes.py` (staff consent, withdrawal, roles, shared counter cover; old POS URL)
  - `edge_core/pos_connectors.py` (Tally date and amount)
  - `backend/app/models.py`; migration `migrations/versions/e0f1a2b3c4d5_phase9_exceptions_and_consent.py`
- **Assistant:** `backend/app/assistant/engine.py` (checks answers, accusation refusal), `backend/app/assistant/tools.py` (`bill_gate_checks` tool)
- **Frontend:**
  - `frontend/src/pages/ChecksPage.jsx`, `frontend/src/pages/StaffPage.jsx`
  - navigation in `frontend/src/App.jsx` (shown to owners and managers only), labels in `frontend/src/i18n/index.jsx`
  - API calls in `frontend/src/api.js`
  - the Labs Operations page now links to the new pages
- **Tests:** `tests/test_phase9_exceptions.py`, `frontend/e2e/phase9-checks.spec.js`; `tests/test_phase5_ops.py` and `tests/test_phase6_roster_and_exceptions.py` updated for the new behaviour.
- **Docs:** `docs/DECISIONS.md` section 17; `features.yaml` entries `pos_exception_matching`, `gate_register_checks` and `staff_consent_roster`.

## What the owner needs to provide to close the gate

1. **A real POS export.** One business day as CSV, from a shop whose counter camera has queue, service, exit and counter zones drawn and was recording that day.
2. **Reviews.** The owner reviews every listed item on the Bill & gate checks page. Precision per rule comes from those marks.
3. **Staff consent.** Staff who agree, using the notice. A Tamil and a Hindi speaker read the translations.
4. **For gate checks.** The guard's register and gate footage for the same days.
