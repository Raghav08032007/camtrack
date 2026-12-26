# Phase 4 report: rules, alerts and reports

Plan item: one metric catalogue and one rule model; every alert carries its clip and the rule that fired it; Telegram, email and web push; dedupe, quiet hours, severity and useful/false-alarm feedback; daily and weekly reports that match the event log exactly.

## Result

The rules engine, the three channels and the reports are built and tested. Of the three gate items, one is met. The other two need things only the owner can provide: a Telegram bot, and real alerts to rate.

| Gate item | Status |
|---|---|
| Real Telegram delivery time measured | **Not met.** Needs the owner's own bot token, which they create with @BotFather and type into Settings themselves. The measuring script is ready (`scripts/phase4/telegram_latency.py`). Measured so far: event → CamTrack sending to a local stand-in for the Bot API, below |
| False alerts per rule measured | **Not met.** The counting is built and tested: per rule, alerts sent, useful, false alarm, unrated, and false alarms per camera per day. But there are no real alerts to rate yet, because no real camera has run |
| Reports match the event log exactly | **Met.** Every report window tested matched the Events page's own API: in tests (local midnight, 23 and 25 hour days, 300 random events over 35 days) and on copies of the three Phase 3 soak databases (473 stored events, 0 mismatches) |

## What was built

| Feature | What the owner gets | Status |
|---|---|---|
| Metric catalogue | Each kind of event with its unit, a plain definition, where it comes from, the values it measures and its accuracy status (read from `features.yaml`). Shown on the Alert rules page; `GET /api/metrics/catalogue` | EXPERIMENTAL |
| Alert rules | Alert rules page: kinds of event, cameras, zones, minimum severity, days and times in shop time (overnight allowed), N times within M minutes, a measured value at or above a threshold, cool-down per camera, which channels, and whether to send in quiet hours. Each rule shows its numbers for the last 7 days. Every shop starts with "Every alert at medium or above" | EXPERIMENTAL |
| Alert log | Every rule decision is recorded: sent (time from event, time to send), failed (the channel's error), or held back (cool-down, quiet hours, below channel minimum, already sent by another rule, no channel). "Alerts sent" on each event; "Recent messages" on the rules page | EXPERIMENTAL |
| Background sender | Uploads no longer wait for Telegram. Retries network errors, 429 and 5xx after 5/15/60/300 s (Telegram's `retry_after` when given), at most 5 attempts; refused messages are not retried | EXPERIMENTAL |
| Telegram | Photo with caption (severity, kind, camera, zone, local time and zone, the rule, a link to the event), then the clip as a document in reply. A 2-minute setup guide in Settings with a "Find my chat ID" button | EXPERIMENTAL (not sent to real Telegram yet) |
| Email | To up to 10 addresses, with photo and clip attached (clips over 15 MB left out). Uses the operator's SMTP sender | EXPERIMENTAL (no real mail server yet) |
| Browser alerts (web push) | "Turn on" in Settings subscribes this browser through the service worker. The alert opens the event when tapped. Our own RFC 8291/8292 code, checked against the RFC's worked example | EXPERIMENTAL (no real push service yet) |
| Quiet hours, time zone | Shop time zone setting; quiet hours in shop time; high and critical still go through unless turned off | EXPERIMENTAL |
| Daily and weekly reports | Reports page: day or week in shop time, events by kind, type, camera and hour, alerts by channel and rule with median time, the owner's ratings, camera online time, CSV, and "Open these events" for exactly the same window. Sent at the chosen hour (daily) and on Monday (weekly) | EXPERIMENTAL |
| Report check script | `scripts/phase4/reconcile_reports.py <db>`: checks every day and week of a copy of a real database against the event log | Tool |
| Telegram timing script | `scripts/phase4/telegram_latency.py`: sends N photo + clip rounds with the owner's bot and records when Telegram accepted each; the token is read from an environment variable or a hidden prompt and never printed | Tool |

## Measured this phase

| What | Result | Conditions |
|---|---|---|
| Event happened → CamTrack's call reached the Bot API stand-in (photo) | 1.08, 1.12, 1.14, 1.12 s (4 browser runs) | The event was stamped 1.0 s before it was uploaded, so CamTrack's own share (upload, rules, queue, background send) was about 0.08–0.14 s. Local stand-in on the same PC: **not Telegram's network or a phone** |
| … clip (document) after the photo | 0.00–0.04 s later | Same; a 3.6 KB test clip |
| Reports vs event log, tests | 35 days + 5 weeks of 305 events, 3 clock-change cases, midnight edges: 0 mismatches | `tests/test_phase4_reports.py`, events made by the test |
| Reports vs event log, soak databases | quick1 179, quick2 122, quick3 172 events; 6 windows; 0 mismatches | Copies of the Phase 3 soak databases (test alerts sent through the real agent → server path); originals checked unchanged by SHA-256 |
| Web push encryption vs RFC 8291 Appendix A | Key, nonce, header and ciphertext identical (144 bytes) | `tests/test_phase4_channels.py` |
| Real Telegram delivery time | **Not measured** | Needs the owner's bot |
| False alerts per rule | **Not measured** | Needs real alerts rated by the owner |

## Tests

| Suite | Result |
|---|---|
| pytest (all, `-m "not integration"`) | **321 passed**, 1 deselected (176 s). 52 are new this phase: rules engine 30, channels 13, reports 9 |
| ruff (`E9,F63,F7,F82,F401`) | Passed |
| vite build | Passed |
| Playwright (all 7 specs, real agent and the test camera relay) | **7 passed** (1.9 min). The new `phase4-alerts.spec.js`: connect Telegram (token, chat ID finder) → write a rule in the browser → alert with photo and clip → photo, caption with the rule's name, and clip received by the Bot API stand-in → "Alerts sent" on the event → false-alarm rating shows in the rule's numbers → daily report total equals the Events page for the same window. Earlier phases unchanged: camera online 8.1 s, first live picture 2.5 s, first recorded stretch 11.9 s, footage playing 2.2 s |
| Migration `b7c8d9e0f1a2` | Up, down, up on a scratch SQLite database; `flask db check` finds no drift; existing shops get the starter rule and Asia/Kolkata |

## Found and fixed

| # | Problem | Now |
|---|---|---|
| 1 | Quiet hours compared UTC hours: in India they started and ended 5.5 hours late | Shop time zone setting; quiet hours and schedules use it |
| 2 | Telegram was called inside the edge upload with a 4-second timeout per channel; a slow Telegram slowed the shop PC's queue, and a failed send was lost without a trace | Queued and sent in the background with retries; every outcome logged |
| 3 | The "Enable Web Push" button registered a made-up address (`https://push.camtrack.local/browser/...`), so no browser could ever receive an alert, while the screen said "Subscribed" | Real subscription through the service worker; the server refuses subscriptions without real browser keys |
| 4 | The channel list returned browsers' push keys to every signed-in user | Only the number of browsers is returned |
| 5 | Any signed-in user, including an installer, could change alert settings, and any value was stored (hours, severities, tokens) | Owners and managers only; values checked |
| 6 | A camera health change sent its own Telegram message and also created an event, so rules could not control it | It goes through the rules once, like any other event |
| 7 | The "offline since" notice gave the time in UTC | Shop time |
| 8 | Found in my own new code: the engine's list of service observations (never alerted) named a type that does not exist and missed `service_observation` | Uses the list from `operational_logic`; a test covers it |
| 9 | Found in my own new code: the report check copied only the `.db` file and missed recent writes held in SQLite's `-wal` file (it counted 134 of 179 events) | Copies with SQLite's backup API from a read-only connection |

## Not tested, and why

- **Real Telegram, email and browser push delivery.** They need the owner's bot token, an SMTP sender, and a VAPID key served over HTTPS. Every request body was checked against local fake servers and the RFCs, but that is not delivery.
- **Phone display time.** A bot cannot see when a phone shows a message. The timing script can record a stopwatch reading the owner types in (`--ask-phone`).
- **Web push in a real browser.** Headless browsers cannot accept the notification permission prompt for a push subscription. The service worker code is not exercised by any test.
- **False alerts per rule on real alerts.** None exist yet.
- **Scheduled reports in the running server.** The scheduler function is tested with a fixed clock; it has not run for a real day.
- **Local MySQL.** Not migrated to this phase's schema (nor Phase 2–3's); `flask db upgrade` there is still waiting for the owner's go-ahead.

## Known limits

- "Sent" means the channel accepted the message, not that a person saw it.
- A send cut off by a server restart is retried after 10 minutes and may arrive twice.
- Telegram captions are cut at 1,024 characters; clips over 50 MB (Telegram) or 15 MB (email) are left out with a note.
- The report total counts every stored event, test alerts included (shown separately), so it always equals the Events page. The older rolling-24-hour figures on the Reports page are not reconciled.
- Zone filters only work for events that carry `zone_id`.
- WhatsApp is not offered: it needs a verified Meta Business account.
- The pages are functional, not polished; Phase 5 does the design pass.

## Needed from the owner to close the gate

1. **A Telegram bot.** In Telegram, open @BotFather, send `/newbot`, then paste the token into Settings → Telegram yourself (please don't send it to me). Press Start in the bot, then use "Find my chat ID". After that I run `scripts/phase4/telegram_latency.py`; it reads the token from an environment variable or a hidden prompt.
2. **For email:** an SMTP sender (host, port, login, from-address) for the server's environment variables.
3. **For browser alerts on a phone:** the app served over HTTPS, plus a VAPID key. I can generate the key with `backend.app.webpush.new_vapid_private_key()`; it goes in the server's environment, not the repo.
4. **Real alerts to rate,** from the real-camera test, for false alerts per rule.
