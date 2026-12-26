# Phase 8 judging sheet: are these suggestions useful?

For the owner or an expert. Each row is one suggestion the advisor made for a test business built from the frozen profiles (made-up businesses; the events are generated test data, not footage).

For each row, write **yes** if you would want this suggestion in your own shop of that kind, **no** if it is wrong, obvious or not worth acting on. Add a comment when you say no. You can fill in the CSV file next to this one instead.

Gate: at least 80% judged useful. Rows: 29. Generated from `tests/fixtures/advisor_profiles_v1.json` (seed 8, 14 days ending 2026-12-24T18:30:00Z).


## Sri Lakshmi Supermarket (retail)

| # | Based on | Suggestion | Evidence | Useful? | Comment |
|---|---|---|---|---|---|
| 1 | data | **“Loitering watch” sends mostly false alarms** 11 of the 13 alerts you rated from “Loitering watch” in the last 14 days were false alarms. Check its zone covers only the area that matters, or give it a longer limit or quieter hours. | Alerts you rated: 13; Rated false alarm: 11; Days looked at: 14 |  |  |
| 2 | data | **Fix Aisle 2's picture** Aisle 2 had 14 blurred-picture notices in the last 14 days. Clean the lens and refocus the camera; a blurred picture misses people. | Blurred-picture notices on Aisle 2: 14; Days looked at: 14 |  |  |
| 3 | data | **Counter left empty around 13:00–14:00** 28 of 28 empty-counter alerts in the last 14 days were between 13:00 and 14:00. Plan cover for the counter then, for example by moving a break. A rule can tell you when it happens. | Counter left unstaffed 13:00–14:00: 28; All of them: 28; Days looked at: 14 |  |  |
| 4 | data | **Queues build up around 19:00–20:00** 12 of 18 long-queue alerts in the last 14 days were between 19:00 and 20:00. Open a second counter or add a hand then. A rule can tell you when the queue gets long. | Long queue 19:00–20:00: 12; All of them: 18; Days looked at: 14 |  |  |
| 5 | data | **Your busiest time is 18:00–20:00** 420 of 882 door-line crossings in the last 14 days (48%) were between 18:00 and 20:00. Plan staff and deliveries around it. | Door-line crossings 18:00–20:00: 420; All door-line crossings: 882; Share: 48%; Days looked at: 14 |  |  |
| 6 | profile | **Turn on the shop pack** The pack adds the usual rules for a shop and lists the zones to draw and where to point cameras. You see everything before anything is added, and it can be undone. | — |  |  |

## Annapoorna Restaurant (restaurant)

| # | Based on | Suggestion | Evidence | Useful? | Comment |
|---|---|---|---|---|---|
| 1 | profile | **Nobody is told about alerts yet** No alert channel is ready, so alerts are only saved on the Events page. Connect Telegram, email or this browser in Settings. | — |  |  |
| 2 | data | **Activity after closing on Kitchen** 14 detections on Kitchen while you were closed in the last 14 days (not counting 30 minutes either side of opening hours), most between 01:00 and 02:00. A rule for after closing would tell you as it happens. | Detections on Kitchen outside opening hours: 14; Busiest hours after closing: 01:00–02:00; Days looked at: 14 |  |  |
| 3 | data | **Queues build up around 20:00–21:00** 42 of 42 long-queue alerts in the last 14 days were between 20:00 and 21:00. Open a second counter or add a hand then. A rule can tell you when the queue gets long. | Long queue 20:00–21:00: 42; All of them: 42; Days looked at: 14 |  |  |
| 4 | data | **Your busiest time is 20:00–22:00** 504 of 924 door-line crossings in the last 14 days (55%) were between 20:00 and 22:00. Plan staff and deliveries around it. | Door-line crossings 20:00–22:00: 504; All door-line crossings: 924; Share: 55%; Days looked at: 14 |  |  |
| 5 | profile | **Turn on the restaurant pack** The pack adds the usual rules for a restaurant and lists the zones to draw and where to point cameras. You see everything before anything is added, and it can be undone. | — |  |  |

## City Care Clinic (clinic)

| # | Based on | Suggestion | Evidence | Useful? | Comment |
|---|---|---|---|---|---|
| 1 | data | **Activity after closing on Pharmacy** 9 detections on Pharmacy while you were closed in the last 14 days (not counting 30 minutes either side of opening hours), most between 22:00 and 23:00. A rule for after closing would tell you as it happens. | Detections on Pharmacy outside opening hours: 9; Busiest hours after closing: 22:00–23:00; Days looked at: 14 |  |  |
| 2 | data | **Counter left empty around 14:00–15:00** 20 of 20 empty-counter alerts in the last 14 days were between 14:00 and 15:00. Plan cover for the counter then, for example by moving a break. A rule can tell you when it happens. | Counter left unstaffed 14:00–15:00: 20; All of them: 20; Days looked at: 14 |  |  |
| 3 | data | **Your busiest time is 11:00–12:00** 31 of 60 detections of people or vehicles in the last 14 days (52%) were between 11:00 and 12:00. Plan staff and deliveries around it. | Detections of people or vehicles 11:00–12:00: 31; All detections of people or vehicles: 60; Share: 52%; Days looked at: 14 |  |  |
| 4 | profile | **Turn on the clinic pack** The pack adds the usual rules for a clinic and lists the zones to draw and where to point cameras. You see everything before anything is added, and it can be undone. | — |  |  |

## Ganesh Logistics (warehouse)

| # | Based on | Suggestion | Evidence | Useful? | Comment |
|---|---|---|---|---|---|
| 1 | data | **Activity after closing on Gate** 21 detections on Gate while you were closed in the last 14 days (not counting 30 minutes either side of opening hours), most between 23:00 and 01:00. Your rule “Gate vehicle” covers this; check its alerts are reaching you. | Detections on Gate outside opening hours: 21; Busiest hours after closing: 23:00–01:00; Days looked at: 14 |  |  |
| 2 | data | **Fix Dock's picture** Dock had 8 camera-moved notices in the last 14 days. Tighten the camera's mount and check its view; then redraw its zones if the view changed. | Camera-moved notices on Dock: 8; Days looked at: 14 |  |  |
| 3 | data | **“Gate vehicle” alerts held back at night** 21 alerts from “Gate vehicle” were held back by your quiet hours in the last 14 days. If you want them at night, tick “also send during quiet hours” on the rule. | Held back by quiet hours: 21; Days looked at: 14 |  |  |
| 4 | data | **Vehicles wait at the gate around 07:00–08:00** 30 of 30 long vehicle waits at the gate in the last 14 days were between 07:00 and 08:00. Have the dock team ready then. A rule can tell you when a vehicle waits too long. | Vehicle waiting at the gate 07:00–08:00: 30; All of them: 30; Days looked at: 14 |  |  |
| 5 | data | **Your busiest time is 06:00–08:00** 140 of 221 vehicles at the gate in the last 14 days (63%) were between 06:00 and 08:00. Plan staff and deliveries around it. | Vehicles at the gate 06:00–08:00: 140; All vehicles at the gate: 221; Share: 63%; Days looked at: 14 |  |  |
| 6 | profile | **Get told when a camera stops seeing** You said cameras always working matters. A rule for picture problems tells you when a camera turns dark, blurred or is moved. | — |  |  |
| 7 | profile | **Turn on the warehouse pack** The pack adds the usual rules for a warehouse and lists the zones to draw and where to point cameras. You see everything before anything is added, and it can be undone. | — |  |  |

## Precision Tools Works (factory)

| # | Based on | Suggestion | Evidence | Useful? | Comment |
|---|---|---|---|---|---|
| 1 | data | **Activity after closing on Bay** 5 detections on Bay while you were closed in the last 14 days (not counting 30 minutes either side of opening hours), most between 21:00 and 22:00. A rule for after closing would tell you as it happens. | Detections on Bay outside opening hours: 5; Busiest hours after closing: 21:00–22:00; Days looked at: 14 |  |  |
| 2 | data | **“Fire watch” sends mostly false alarms** 7 of the 7 alerts you rated from “Fire watch” in the last 14 days were false alarms. It uses an experimental colour or shape check, not a tested detector: turn it off unless you want to keep testing it. | Alerts you rated: 7; Rated false alarm: 7; Days looked at: 14 |  |  |
| 3 | data | **“Counter cover” can never fire** “Counter cover” had 0 matching events in the last 14 days, and it can't fire yet: no camera has a counter zone drawn. Draw one on the camera that sees it, or turn the rule off. | Matching events: 0; Days looked at: 14 |  |  |
| 4 | data | **Draw a zone on Shop floor** Shop floor has 0 zones, so zone-based measurements are not configured yet. You said it sees the shop floor: draw a zone for how long people stay on it. | Zones on Shop floor: 0 |  |  |
| 5 | data | **Your busiest times are 08:00–09:00 and 18:00–19:00** 400 of 520 door-line crossings in the last 14 days (77%) were between 08:00 and 09:00 and between 18:00 and 19:00. Plan staff and deliveries around it. | Door-line crossings 08:00–09:00: 187; Door-line crossings 18:00–19:00: 213; Both busy times together: 400; All door-line crossings: 520; Share: 77%; Days looked at: 14 |  |  |
| 6 | profile | **Get told when a camera stops seeing** You said cameras always working matters. A rule for picture problems tells you when a camera turns dark, blurred or is moved. | — |  |  |
| 7 | profile | **Turn on the factory pack** The pack adds the usual rules for a factory and lists the zones to draw and where to point cameras. You see everything before anything is added, and it can be undone. | — |  |  |
