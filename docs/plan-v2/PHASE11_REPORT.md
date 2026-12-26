# Phase 11: phones, branches, API and webhooks, CamTrack Box

**Date:** 26 December 2026
**Status:** Built and tested on this PC with synthetic data and the test camera relay; **EXPERIMENTAL**.
**Gate not met** (needs real phones and a real box).

| Gate part (MASTER_PLAN row 11) | Status |
| --- | --- |
| Mobile E2E on real phones | **Not met.** Every owner page passes at 4 screen sizes in desktop Chromium emulation (360, 390, 412 and 768 px wide). No real phone, iOS Safari or slow mobile network was tested. |
| Branch roll-ups correct | **Met on synthetic data.** The totals row is counted separately from the branch rows and compared with them. Tested on 60 random events, plus repeated and failed alert sends. Not yet checked on a real multi-branch shop. |
| Box connects cameras in under 10 min | **Not met on hardware.** On this PC with the test relay, a fresh box went from first start to a camera online in 12.1-12.8 s of machine time (3 runs). No physical box, systemd or real shop network has been tested. |

Still needed from the owner: test phones, and a box hardware choice and budget. Phase 11 is not committed and no
production database change was made.

## What the owner gets

### Branches (`/branches`)

- One row per branch for today, the last 7 or the last 30 days. Each row shows:
  - cameras online;
  - events;
  - serious alerts not yet looked at;
  - alerts sent;
  - events per camera;
  - events by severity.
- A totals row, and a sentence saying whether the branches add up to the totals.
- On a phone each branch is a card with every figure visible.
- **Logins limited to chosen branches.** In **Settings → Team and branches** the owner picks which branches each
  person sees ("Every branch, including new ones" or a list). The limit applies at once.
- A limited login sees only Branches, Live and Alerts & Clips, and only its own branches' cameras, events, photos
  and clips. Every other page and endpoint is refused.

### API and webhooks (**Settings → API and webhooks**, owner only)

- **Read-only API keys** with scopes (events, cameras, daily counts). A key is shown once, and revoking it stops it
  at once. No photos, clips, plate text, camera addresses or passwords are returned.
- **Signed webhooks.** Each new event is sent to the owner's https address with a signature the receiving app can
  check. Failed sends are retried for about 8.5 hours.
- **Send a test** button, and a list of the last 30 deliveries.
- Guide for developers: `docs/API.md`, with signature-check code in Python and Node. The test suite runs that code
  against CamTrack's own signer.

### Phone app

- **Installable.** The manifest describes only what exists, with real icons (192, 512 and a maskable 512) and
  shortcuts to Live and Alerts.
- **Offline notice:** "No internet connection on this phone. Nothing new will show until it is back. The server still
  sends alerts to Telegram and email."
- **Save mobile data** switch on Live. It is remembered, and it is on by default when the phone asks to save data.
  Measured on the test stream at 390 px, three runs:

  | Mode | Data | Frames |
  | --- | --- | --- |
  | Normal | 1.33-1.79 MB a minute (about 80-107 MB an hour) | 2.50-3.35 a second |
  | Save mobile data | 0.25-0.28 MB a minute (about 15-17 MB an hour) | 0.90-1.00 a second |

  These are for the test relay's picture only. A real camera's picture will give different numbers.

### CamTrack Box

- `box/install.sh` prepares a Debian, Ubuntu or Raspberry Pi OS box:
  - creates a service user;
  - installs the agent;
  - prints an 8-digit setup PIN once, for the label;
  - writes the config;
  - installs a hardened systemd service.
- The owner opens `http://camtrack-box.local:8090` on the shop Wi-Fi, types the PIN and the app's pairing code, and
  the box starts its agent.
  - Five wrong PINs lock the page for 10 minutes.
  - The page never shows the PIN or the agent key.
- The Add Camera wizard now says how to pair a box. Guide: `docs/BOX.md`.

## Test results (measured)

### Phase 11 tests

| Test file | Result |
| --- | --- |
| `tests/test_phase11_api_webhooks.py` | 10/10 |
| `tests/test_phase11_branches.py` | 4/4 |
| `tests/test_phase11_box.py` | 4/4 |
| `tests/test_phase11_docs.py` | 3/3 |
| `frontend/e2e/phase11-branches-api.spec.js` | passed |
| `frontend/e2e/phase11-mobile.spec.js` | passed (4 sizes x 8 pages = 32 page checks; axe on all 8 pages at 390 px) |
| `frontend/e2e/phase11-box.spec.js` | passed 3 times (12.8, 12.2 and 12.1 s from start to camera online) |

The branches test also walks every registered `/api` endpoint, more than 150, and checks that each one refuses a
branch-limited login.

Box timing in detail (last run): page up 0.4 s, paired 2.0 s, agent online 4.0 s, then 8.1 s from adding the
camera to it being online.

Controls on the 8 owner pages are 24-43 px tall. Every one passes WCAG 2.2 AA (24 px minimum). Some are below the
44 px comfort size: at most 16 on one page (Settings).

### Checking the checks (mutation runs)

Each safeguard was broken on purpose, one at a time, to confirm that a test fails:

| Safeguard broken | Caught by |
| --- | --- |
| 12 safeguards: the fail-closed branch guard; branch filters on events, cameras, stored files and search; branch totals; the private-address check; the signature check; retry backoff; plate removal from the API; key scopes; revoked keys | 12/12, Phase 11 Python tests (rerun after the last code changes) |
| Totals count an event sent on two channels twice | branch roll-up test (add-up check fails) |
| The "every grid is one column" rule removed | phone test (Reports scrolls sideways at 3 sizes) |
| The age check removed from the documented signature code | both docs tests (Python and Node accept a 10-minute-old message) |
| Webhook sending put back into the alert sender | alert/webhook separation test |

### Installer (container, Debian 13, Python 3.11)

`install.sh --no-systemd --skip-packages` took 40 s. Checked:

- file owners and modes: PIN `root:camtrack 0640`, config `camtrack 0640`;
- no development config or queue shipped;
- the service user can read the PIN and `nobody` cannot;
- `status.json` answers;
- a second run keeps the PIN and does not print it.

### Database

Migration `a2b3c4d5e6f7` (`users.site_ids`, `api_keys`, `webhook_endpoints`, `webhook_deliveries`) on a scratch
SQLite file: upgrade, downgrade and upgrade again worked, and `flask db check` found no differences from the models.

### Full gate

| Check | Result |
| --- | --- |
| Full Python suite | 405 passed, 1 deselected (the integration test), in 252 s |
| Ruff (E9,F63,F7,F82,F401) | Passed |
| Frontend production build | Passed |
| Playwright, all 28 specs | 28/28 passed in 5.3 min with the final code (an earlier run, before the last screen changes, was also 28/28 in 5.4 min) |

## Bugs found and fixed in this phase

Found by the checks above, not by luck:

- **Webhooks could delay alerts.** Webhooks were sent inside the alert sender's round. A dead webhook address
  (5-second timeout, up to 20 sends a round) could hold Telegram and email alerts back by up to 100 s. Webhooks now
  have their own thread, and a round stops starting new sends after 15 s.
- **Today and Reports scrolled sideways on phones** when a camera or event name was long, by up to 157 px. The cause
  was CSS grids with no column template, which grow to fit their widest text. The pattern was in about 30 grids, so it
  is fixed once in `index.css`.
- **Branches hid three of seven columns on phones** behind a sideways scroll with no hint. Phones now get cards.
- **The branch totals row put its numbers in header cells**, so screen readers read them as headers. They are now
  data cells, and the totals row also counts alerts sent and events per camera.
- **The shop PC "Revoke" button was 16 px tall and acted on one tap.** It is now a full-size "Disconnect" button that
  asks first. API key "Revoke" and webhook "Remove" ask first too.
- **The Today camera strip could not be scrolled by keyboard.** axe flagged it; it can now take focus.
- **The API rate limit could not be configured.** `PUBLIC_API_RATE_PER_MIN` is now read from the environment.
- **Rate-limit counts leaked between keys** in tests, because they were stored by database row id. They are now
  stored by the key's unique prefix.
- **Branch limits were cached for the whole app context** instead of per request, so one request's limits could
  apply to the next. They are now cached per request.
- **Two allowlist names were misspelt** (`search.*`, `api.health`). Because the guard fails closed, those pages were
  refused for limited logins. A test now checks that every allowlisted name exists.
- **An invented default server address** (`app.camtrack.in`) was in the box software. It was removed; the address
  comes from the installer.
- **The box restart backoff reset** was based on when the box started, not when the agent started. Fixed.
- **The installer wrote a setting the agent does not read** (`recordings_dir`). It now writes `recording: dir:`.
- **The offline notice said alerts are sent "from the shop".** They are sent by the server; the wording is fixed.
- **The phone test itself had a bug:** it reported "no bottom bar" on every page, because `offsetParent` is always
  null for fixed elements. Fixed, and the test now names the elements that stick out when a page scrolls sideways.

## Not tested, and why

- **Real phones** (Android Chrome, iPhone Safari), installing the app, push notifications on a device, and live
  view on mobile data. Needs test phones.
- **A physical box and systemd.** Containers have no systemd, and there is no hardware yet. Not measured:
  - `camtrack-box.local` name lookup on real routers and phones;
  - how many cameras one box can analyse;
  - the 10-minute target with a person doing every step.
- **Webhooks to a real third-party service.** Only local receivers in tests.
- **Tamil and Hindi** for the new screens. They show English for now.
- **Floor plan** (in the old roadmap) is left out: it is not in the MASTER_PLAN row for this phase.

## Owner decisions needed

1. **Test phones:** which Android and iPhone models to test on.
2. **Box hardware and budget:** which mini PC or Raspberry Pi 5 to buy for the first box. This report does not
   recommend a model or price.
3. **Push Phase 11** to GitHub (branch `phases-2-to-9`) when you are happy with it.
4. **Database upgrade:** migrations `c8d9e0f1a2b3` to `a2b3c4d5e6f7` are not applied to the local MySQL database.
