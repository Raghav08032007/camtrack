# Phase 10: AI search and vehicle intelligence

**Date:** 26 December 2026
**Status:** Built and tested on synthetic data; **EXPERIMENTAL**. **Gate not met.**

The gate has two parts:

| Gate part | Status |
| --- | --- |
| Search precision on labelled queries | Measured only on a synthetic set written by the developer (30 queries, 100% precision after one fix). Real precision comes from the owner's Right / Wrong marks on real events; there are none yet. |
| Plate-read accuracy on real gate footage | Not measured. No plate reader is installed (licence of the trained weights not confirmed) and there is no gate footage. |

Two owner decisions are still open: which plate reader to use (if any), and the cloud AI cost decision. Search
works without any AI model or cloud call.

No production database change was made. Phase 10 is not committed; Phases 2-9 are pushed on the branch
`phases-2-to-9`.

## What the owner gets

### Search in plain words (Alerts & Clips page)

The search box on the events page takes a question such as "trucks at the gate yesterday evening", "people at the
counter after 9 pm", "நேற்று இரவு யாராவது வந்தார்களா" or "कल रात गोदाम में कोई". CamTrack turns it into filters and
shows each one as a chip:

| Understood | Examples |
| --- | --- |
| What happened | intrusion, after hours, loitering, counter empty, crowd, gate entry/exit, watch-list vehicle, camera offline |
| Vehicle type | truck, car, bike, auto (from the detector's label) |
| Where | camera names and zone names in the shop's own setup ("counter" alone is a place) |
| When | today, yesterday, last night, this/last week, weekday names, dates ("24 dec", "2026-12-20"), last N hours/days, morning/afternoon/evening/night, after/before/between hours; in English, Tamil and Hindi |
| Other | severity ("serious", "high"), the owner's rating ("marked wrong"), number plate or "ending 1234" (owner/manager only) |

Words it could not use are listed ("Skipped: purple, elephant"). If it understood nothing, it shows nothing and says
so, instead of the latest events. Each result has **Right** and **Wrong** buttons (with undo); the page shows search
precision from these marks.

The assistant answers "find …" / "search …" (and the Tamil and Hindi verbs) with the same search, and links to the
results.

### Vehicles (`/vehicles`, owner and manager)

- **Plate reading switch.** Off by default. Only the owner can turn it on (audit-logged). While it is off, plate text
  sent by an edge agent is deleted before it is saved.
- **Visits.** Today / 7 days / 30 days of gate visits: time, camera, vehicle type, plate ("not read" when there is
  none), how long it stayed when a track was seen, and a link to the footage. Counts by type, plates read, known,
  watch-list and unknown plates.
- **Vehicle lists.** Known (staff, supplier) and watch-list plates with a label. A watch-list plate at the gate creates
  a high-severity event, and the owner's alert rules decide who is told. The alert says plate reads can be wrong.
- **Bill & gate checks** now pair register lines with camera visits by plate first, and list a line when the register
  plate and the plate read clearly differ.

The page says plainly that no plate reader is installed yet, so plates show as "not read".

### Who sees plates

Owner and manager only. Other roles get events with the plate fields removed everywhere (events list, event detail,
search, assistant), and a plate search returns nothing with a note.

## Plate reader: why none is installed

Checked on 26 December 2026 from the projects' own LICENSE files and documentation:

| Candidate | Code | Trained weights / data | India plates |
| --- | --- | --- | --- |
| fast-plate-ocr (text reader) | MIT | No licence stated | Not stated |
| open-image-models (plate detector) | MIT | No licence stated; a YOLOv9 model without saying which implementation (the original is GPL-3.0, another rewrite is MIT) | Not stated |

Under the plan's rules (check every licence; no AGPL) these cannot be bundled until the terms of the weights are
confirmed. Instead, CamTrack has an engine-agnostic slot (`edge_core/plate_reader.py`): a reader is chosen with the
`CAMTRACK_PLATE_READER` setting, gets the vehicle crop from the gate analyzer, and returns text and confidence. All the
plate handling after that (Indian format check, look-alike fixes, matching, lists, gate pairing) is built and tested
with typed plate reads.

## Test results (measured)

### Phase 10 tests

| Check | Result |
| --- | --- |
| Phase 10 backend tests (`tests/test_phase10_search_vehicles.py`) | 11/11 passed |
| Plate format and look-alike fixes (in those tests) | Indian standard, Delhi "DL 3C" style and BH series accepted; ambiguous reads left unchanged; list matching never confuses two similar plates |

### Labelled search set (`scripts/search_eval.py`, `tests/fixtures/search_queries_v1.json`)

4 cameras, 3 zones, 16 synthetic events, 30 queries (English, Tamil, Hindi), each with the event ids that should come
back. Written by the developer, so this is a regression check of the parser, not a measure of real search quality.

| Run | Exact queries | Precision | Recall |
| --- | --- | --- | --- |
| First run | 29/30 (96.7%) | 42/42 (100%) | 97.7% |
| After the fix | 30/30 (100%) | 43/43 (100%) | 100% |

The miss in the first run was "TN45A81234" (8 read instead of B): the plate finder needed an exact pattern. It now
tries the look-alike fix on each group of words. Results are saved in `local/phase10/`.

### Earlier assistant evaluations (rerun after adding search to the assistant)

| Evaluation | Result |
| --- | --- |
| Phase 6, 50 questions | 50/50; refusals 10/10; 0 invented numbers |
| Phase 6, 30 paraphrases | 30/30 |
| Phase 7, 30 rule requests | 30/30; 0 notifications without a matching rule |

### Browser test (`frontend/e2e/phase10-search-vehicles.spec.js`)

The owner turns plate reading on, checks that a plate sent while it was off was dropped, adds a watch-list plate,
sees the watch-list event and the visit with its plate, searches in plain words (chips, total, Right/Wrong marks and
undo), sees skipped words for "purple elephant", clears the search, and the accessibility scan passes at 390 px and
1440 px. Passed.

### Full gate

| Check | Result |
| --- | --- |
| Full Python suite | 384 passed, 1 deselected (the integration test), in 467 s. The first run, at the same time as Playwright, had 383 passed and 1 failed (the live-view timing test, see below) |
| Ruff (E9,F63,F7,F82,F401) | Passed |
| Frontend production build | Passed |
| Migration `f1a2b3c4d5e6` on a scratch SQLite file | Upgrade, downgrade and upgrade again worked; `flask db check` found no differences from the models |
| Playwright, all 25 specs | 25/25 passed in 7.7 min (run at the same time as the Python suite, with the test camera relay up) |

## Bugs found and fixed in this phase

- **"Night entry" found nothing.** The word "night" was taken as a time before the event words were read. Event words
  are now read first; "last night" and "at night" are still times.
- **A misread plate was not found.** See the labelled set above.
- **The old search matched words, not meaning.** It scored word overlap on the latest 300 events only, so older events
  were never found and "night" matched every after-hours event. Replaced.
- **Two old tests used an event type that does not exist** (`vehicle_gate`). Fixed to `vehicle_gate_entry`.
- **The Vehicles page went blank after a reload** while the user's role was still loading. Fixed; found by the browser
  test.
- **Plates were visible to every role** in the events list and event detail. Now owner and manager only.
- **A live-view timing test failed on a busy machine.** `test_direct_live_view_serves_the_newest_frame_and_never_falls_behind`
  (Phase 3, code unchanged this phase) failed in the first full run and 3 times alone: the fake camera read 30 frames
  in 1.59 s, against a bar of 50 a second. Another project was using the CPU at the time (resizing and encoding one
  small picture took 15-20 ms instead of 1-2 ms), and `sleep(0.01)` takes about 15 ms on Windows. The test guards
  against the old reader that slept between reads (one read per 0.25 s); the bar is now 3x that old rate, which
  still catches the old bug. It then passed 3 times in a row.

## Not tested, and why

- **Plate-read accuracy.** Needs a reader whose weights we may use, and labelled crops from real gate footage. A harness
  for that (`scripts/plate_eval.py`) is not written yet; the scoring function (`plates.score_reads`: exact reads, not
  read, character error rate) is built and tested.
- **Real search precision.** Needs the owner to search real events and mark results Right or Wrong for a while.
- **Watch-list alerts on a real gate.** Needs a reader and footage; tested only with typed plate reads.
- **Native-speaker review** of the Tamil and Hindi search words.
- **Cloud AI search.** The existing photo search (Gemini) is unchanged and still needs the organisation's cloud AI
  opt-in. No new cloud call was added; the cost decision is the owner's.

## Owner decisions needed

1. **Plate reader.** Confirm the terms of a reader's trained weights (or choose a paid/self-trained one) before anything
   is installed.
2. **Cloud AI cost.** Whether search should ever use a cloud model, and with what monthly limit.
3. **Database upgrade.** Migrations `c8d9e0f1a2b3` to `f1a2b3c4d5e6` are not applied to the local MySQL database.
