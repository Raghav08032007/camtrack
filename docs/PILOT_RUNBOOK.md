# CamTrack pilot runbook

**For:** whoever runs CamTrack's pilots (recruits the shops, helps them set up, collects their reports).
**Goal (MASTER_PLAN, Phase 13):** 3–5 shops use CamTrack for at least 2 weeks each; accuracy and false alerts are
measured per shop; each feature gets a promotion decision from those numbers. Anything below its gate is demoted, not
hidden.

## 1. Choose the shops

- 3 to 5 shops. Mix the business types CamTrack is sold to (for example a retail shop, a restaurant, a small factory
  or warehouse gate), so one kind of shop does not decide for all.
- Each has at least one camera CamTrack can read (RTSP from the camera or the DVR/NVR), a PC or CamTrack Box that can
  stay on, and an internet connection.
- The owner (or a manager) agrees to **rate every alert** as correct or false alarm, ideally the same day. Unrated
  alerts do not count, and a shop with fewer than 9 in 10 alerts rated is not counted for that feature.
- The owner agrees to answer the weekly questions (2 minutes).

## 2. Before installing

- Read `docs/PRIVACY.md` with the owner and set up the signage (Settings → Signage and staff notice). The privacy
  text is a draft until a lawyer reviews it against India's DPDP Act; tell the owner that.
- **The owner types every camera password.** Never ask for it, guess it or try a default password.
- If staff are covered by bill or counter checks, follow the staff consent flow first (the "Staff & consent" page).
- Footage stays in the shop. Nothing in the pilot sends video anywhere.
- A written pilot agreement is the business's job, with a lawyer. It should at least cover: the pilot dates, that
  the shop may stop at any time, what the pilot report contains (section 5), who receives it, and that CamTrack may
  use the shop's figures (by shop code, not name) in its accuracy report.

## 3. Setup (day 0)

1. Create the shop's account and connect the cameras with the wizard (`docs/REAL_CAMERA_TEST_CHECKLIST.md`). The
   scorecard records how long this took: from the first camera added to the first camera online.
2. Draw the zones and rules the owner actually wants (Rules, or ask the assistant). Do not add rules just to produce
   alerts.
3. Set up alert delivery (Telegram, email or browser: `docs/INTEGRATIONS_SETUP.md`) and send a test alert.
4. The **owner** opens Settings → Pilot programme, reads what the pilot records, ticks the box and starts the pilot
   (14–90 days). The shop gets a code like `P-3FA9C1`; that code, not the shop's name, is used from now on.

## 4. During the pilot

- **Daily:** the owner rates new alerts on Alerts & Clips. Check the scorecard's "not rated yet" count.
- **Weekly:** the owner or a manager answers the weekly questions in Settings → Pilot programme (how useful 1–5,
  would they pay, and, only if they want to, a monthly price they would pay).
- Watch camera uptime on the scorecard. A camera's false alerts per day appear only after it has been online for
  24 hours; cameras online less than that are left out of the false-alert gate.
- Do not change rules mid-pilot just to improve the numbers. If a rule is wrong for the shop, change it and write
  down the date: the alerts before and after measure different things.

## 5. Ending and collecting the report

1. After at least 14 days, the owner presses **End the pilot**, then **Download pilot report**. Comments are left out
   unless the owner ticks "Include the written comments".
2. The report holds counts and measured figures only: alerts and ratings per feature and per numbered camera, setup
   and delivery times, camera uptime, days of use per login and per part of the app, and the weekly answers. It has
   no shop name, camera names, footage, people, e-mail addresses, camera addresses or passwords.
3. The owner sends the file to you. Keep the files in a private folder (for example `local/pilots/`, which git
   ignores). Do not edit them: a checksum shows when a file was changed (it catches accidents, not deliberate edits).

## 6. Promotion decisions

```
python scripts/pilot_promotion.py local/pilots/ --out-md local/pilots/PROPOSAL.md --out-json local/pilots/proposal.json
```

The script refuses changed files and repeated shop codes, then applies the rules in `edge_core/pilot.py`:

| Rule | Value |
| :--- | :--- |
| Shops counted for a feature | at least 3, each with a pilot of at least 14 days and at least 90% of that feature's alerts rated |
| REAL | precision at least 85% over at least 50 rated alerts (pooled over the counted shops); no camera above 5 false alerts per day (cameras online at least 24 h); a passing end-to-end browser test listed in features.yaml |
| BETA | precision at least 70% |
| Otherwise | EXPERIMENTAL |
| Fire/smoke, fall | stay EXPERIMENTAL until a measured model replaces the heuristic |
| Features that raise no alerts | no precision to gate on: their use per shop is shown and the owner decides |

The proposal also shows precision with its 95% range (Wilson), precision if every unrated alert were wrong, shops
whose own precision was under 70%, and the owners' answers.

**The script never edits `features.yaml`.** A person reads the proposal and changes the statuses, with the proposal
file as the evidence, then re-runs the full test gate.

## 7. Not allowed during a pilot

- Inventing, rounding or "cleaning" numbers. Report failures as they are.
- Showing a feature as better than its status. A demoted feature is labelled, not hidden.
- Copying footage off the shop's premises.
- Asking for, guessing or trying camera passwords.
