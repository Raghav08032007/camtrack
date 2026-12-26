# Phase 12: billing, privacy, security hardening

Date: 2026-12-26. Branch `phases-2-to-9`, not committed yet.

## Gate

| Gate part (MASTER_PLAN row 12) | Status |
| --- | --- |
| Security suite (auth bypass, IDOR, injection, SSRF) passes | **Met in automated tests.** 47 tests: every endpoint walked without a login, with forged, expired, cross-shop and deleted-login tokens, as each role, and as another shop (IDOR); bad and huge inputs on every endpoint; 27 unsafe camera addresses (SSRF) plus a real listener that must get 0 connections. The suite found and this phase fixed one real SSRF hole and 14 crashing endpoints. No outside penetration test has been done. |
| Key rotation done | **Ready, not run on real data.** Rotation now also covers webhook secrets and two-step sign-in secrets, and an end-to-end test rotates a database and signs in with the new key. Running `--apply` on the real database waits for the owner's OK. |
| Privacy E2E | **Met in the browser on test data.** One Playwright test signs up, turns on two-step sign-in, downloads the data copy, deletes footage for a time window, reads the audit log and closes the account. Blur on real faces is **not measured** (see below). |
| Billing E2E in test mode | **Not met.** The whole subscription life cycle passes against a local stand-in for Razorpay's API, which counts as a unit test. Razorpay test mode needs the owner's test keys and plans in `.env`; the check script is ready (`scripts/razorpay_test_mode_check.py`). |
| Owner items: payment account, DPDP review | **Open.** Test mode works without KYC; live payments need business KYC. The privacy text is a draft for a lawyer to review. |

## What the owner gets

### Settings → Privacy and records (owner; managers see the summary)

- What is stored and for how long, counted from the server (files and MB).
- **Download my data**: one JSON file of every record kept for the shop, without passwords, keys, hashes or tokens.
- **Delete footage**: for a time window (the shop's local time) and optionally one camera. Photos and clips go; the
  alerts stay so counts stay right. Asks first, then says how many files and alerts were affected.
- **Audit log**: who did what and when, newest first, 50 at a time, filterable by action.
- **Close account**: needs the exact shop name and the owner's password; deletes every record and stored file on the
  server and signs everyone out at once. Recordings on the shop PC are removed by uninstalling there; the screen says so.

### Settings → Sign-in codes

Turn on with any authenticator app (QR code drawn on the server, or the key typed in). After that, signing in asks for
the 6-digit code. Turn off with a current code.

### Settings → Plan and billing, and the pricing page

The pricing page shows the owner's plans from `BILLING_PLANS`, or "Prices not set yet" when there are none. No prices
are written in CamTrack. Settings shows the subscription status and a cancel button.

### Shop PC

Clips sent to the server are face-blurred by default. If blurring fails, the clip is not sent.

### Security changes the owner does not see

Role policy on every request; camera addresses checked before the server opens them; sign-in lockout after 10 wrong
passwords in 15 minutes; CSV downloads cannot run spreadsheet formulas; emergency links last at most 4 hours.
Details and reasons: docs/DECISIONS.md section 20.

## Test results (measured)

### Phase 12 tests

| Test file | Result |
| --- | --- |
| `tests/test_phase12_security.py` | 47/47 |
| `tests/test_phase12_billing.py` | 5/5 |
| `tests/test_phase12_privacy.py` | 9/9 |
| `frontend/e2e/phase12-privacy-security.spec.js` | passed (11.2 s); axe at 390 and 1440 px: no serious or critical issues |

### Checking the checks (mutation runs)

`mutate12.py` broke one safeguard at a time, ran the Phase 12 tests and put the code back.

| Safeguards broken | Caught |
| --- | --- |
| Roles: MFA-pending tokens accepted; cross-shop token accepted; owner-only writes open to managers | 3/3 |
| Two-step sign-in: a code works twice; unlimited tries; setup re-reads the secret; login skips the code | 4/4 |
| Login: no lockout; unknown email skips hashing | 2/2 |
| SSRF: link-local/metadata allowed; names not pinned; FFmpeg follows http redirects; discovery on a cloud server | 4/4 (link-local was missed on the first run; a test was added, then caught) |
| CSV formulas pass through; huge ids reach the database | 2/2 |
| Billing: signature ignored; finished subscription revived; older events applied; Checkout trusts the request's id; unpaid subscription counts | 5/5 |
| Billing: duplicate events applied | not caught, and cannot be: the unique index on the event id rejects the duplicate anyway (equivalent mutant) |
| Privacy: export leaks secrets; closing keeps files; delete ignores the camera; retention does not clear events; unlimited emergency links; unblurred clip sent | 6/6 |
| Key rotation skips webhook secrets | 1/1 |

Total: 27 of 28 caught, 1 equivalent.

### Blur round trip (real recordings, no faces)

12 one-minute recording segments from the Phase 3 soak (test relay footage): every segment decoded and re-encoded,
300 frames in and 300 out each, valid WebM, about 5.3 s of blur work per 60 s segment on this PC. The footage has no
faces, so this proves the clip survives blurring, **not** that faces are blurred. Blur accuracy needs consenting
footage with faces from the shop.

### Database

Migration `b3c4d5e6f7a8` (two-step sign-in fields, subscriptions, billing events) on SQLite: upgrade, check (no drift),
downgrade, upgrade, check all passed. Not yet applied to the local MySQL database (waits for the owner's OK).

### Full gate

| Check | Result |
| --- | --- |
| Full Python suite | 467 passed, 1 deselected (the integration test), in 329 s |
| Ruff (E9,F63,F7,F82,F401) | Passed |
| Frontend production build | Passed (8.7 s) |
| Playwright, all specs | 29/29 passed in 5.8 min with the final code (the first full run was 28/29: the flaky scan in bug 10) |

## Bugs found and fixed in this phase

1. **The server followed http camera redirects** (SSRF). A camera address that redirected to a loopback address was
   opened, through the FFmpeg fallback. The server now reads http cameras itself without redirects and never hands
   them to FFmpeg.
2. **14 endpoints answered 500** to huge, negative or non-number query values. All now answer 400.
3. **Two-step sign-in could be skipped and codes reused.** Rewritten (see DECISIONS section 20).
4. **An emergency link asked for 0 minutes got 30.** Now refused.
5. **Closing an account crashed while logging** (it read the deleted shop). Ids are captured first.
6. **The privacy summary was not readable by screen readers** (a paragraph inside a definition list; found by axe in
   the new browser test). Fixed.
7. **The pricing page said "Prices not set yet" twice.** Fixed.
8. **Invented price tiers and an invented cost estimate** (`edge_core/plans.py`, `estimated_cost_inr`) were removed.
9. **The signage promised more than the code does.** It now promises blur only when blur is on, calls it best effort,
   and says CamTrack does not recognise faces.
10. **A flaky accessibility check.** The first full Playwright run had 28 of 29 passing: axe scanned Phase 10's
   pressed button halfway through its colour change and measured 4.49:1 (the still button is 5.02:1). Every axe
   scan in the 9 specs now first waits for running transitions to finish (`frontend/e2e/settle.js`, at most 2 s). To
   check this does not hide real faults, the green was lightened to one that truly fails (#22c55e, 2.28:1 with white text); the
   Phase 10 spec then failed on colour contrast, as it should.

## Not done in this phase

- Razorpay test mode run (owner's test keys), live payments (KYC).
- Legal review of docs/PRIVACY.md and the signage against India's DPDP Act.
- Blur accuracy on real faces.
- Key rotation `--apply` and the MySQL migration on real data.
- SSO (OIDC); a rate limit shared across several server processes; backups and a tested restore; an OWASP ASVS L1
  checklist; recovery codes for two-step sign-in. These were in the old roadmap's detail for this phase and are
  carried forward.
