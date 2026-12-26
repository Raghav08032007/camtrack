# Phase 5 usability test (3 first-time owners, about 15 minutes each)

The Phase 5 gate is: **3 first-time owners finish 5 core tasks unaided, with success and time recorded**.
This sheet is the protocol. Results go in the table at the end and are copied into `PHASE5_REPORT.md`.
Nothing here has been run yet: it needs three real people.

## Who

- Three people who run or work in a small shop, restaurant or workshop, and who have **never seen CamTrack**.
- Preferably at least one who reads Tamil and one who reads Hindi more comfortably than English. They do the test
  in their own language and also note any wording that is wrong or unnatural (this doubles as the native-speaker
  review the plan asks for).
- Each person uses **their own phone** (the app is phone-first). The facilitator may use a laptop for task 5 only
  if the person prefers.

## Before each session (facilitator, 5 minutes)

1. Start the app with real data or the test relay, not a demo screen:
   - Make a fresh shop account for the person, with one site and **two cameras** (the test relay camera is fine).
   - Have **at least 3 events today**, two of them high severity, with snapshots.
   - Leave the alert channels **empty**, because task 4 connects one.
2. Have a Telegram account ready on the person's phone, or use the browser-alerts option.
3. Open a stopwatch. Do not show the app before the session starts.

## What to say (read aloud)

> "We are testing the app, not you. Please think aloud: say what you are looking for and what you expect to happen.
> I can't help during a task. If you get stuck for two minutes, tell me and we'll move on; that is useful for us."

## The five tasks

Read each task aloud and start timing when you finish reading. Stop when the success condition is met, or after
**3 minutes** (mark as not finished). Do not point at the screen.

| # | Task (read aloud) | Success when | Owner job tested |
|---|---|---|---|
| 1 | "Is every camera in your shop working right now?" | They give the right answer (from the status line or the camera list) | Today |
| 2 | "Something serious happened today. Find it and watch what the camera saw." | The clip or snapshot of a high-severity event is open | Alerts & Clips |
| 3 | "That alert was a false alarm. Tell the app." | The event is marked as a false alarm (feedback saved) | Today or Alerts & Clips |
| 4 | "Make sure the app messages you when something serious happens." | A channel is connected and a test alert arrives on their phone | Settings / Rules |
| 5 | "How many events were there yesterday, and on which camera?" | They read the right numbers from Reports | Reports |

Optional, if time remains: "Look at your front door camera live." (success: the live picture shows).

## What to record per task

- **Time** in seconds (from the end of the task text to success).
- **Result**: finished unaided / finished with a hint / not finished.
- **Errors**: wrong screen opened, wrong button tapped, backtracking (count them).
- **Quotes**: words that confused them, places they hesitated, labels they misread.

## After the session (2 minutes)

Ask:
1. "What was the hardest part?"
2. "Was any word unclear or wrong?" (Tamil/Hindi readers: note the exact string and a better wording.)
3. "Would you use this in your shop? Why or why not?"

## Pass rule

- Gate passes when **all 3 people finish all 5 tasks unaided**.
- A task finished with a hint counts as **not unaided**. Fix the cause, then retest that task with a new person.
- Report the median and the slowest time per task. Do not round, and report failures.

## Results (fill in)

| Person | Language | Phone | T1 s | T2 s | T3 s | T4 s | T5 s | Unaided (of 5) | Notes |
|---|---|---|---|---|---|---|---|---|---|
| P1 | | | | | | | | | |
| P2 | | | | | | | | | |
| P3 | | | | | | | | | |

Wording problems reported (string key from `frontend/src/i18n/index.jsx`, what was shown, suggested wording):

| Key | Language | Shown | Suggested |
|---|---|---|---|
| | | | |
