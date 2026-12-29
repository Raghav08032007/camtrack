# Accuracy check, 27 December 2026

A check of every accuracy measurement that can run on the development PC, after Phase 13. No feature's status
changed: none of this is real shop footage, so `features.yaml` stays as it was (36 EXPERIMENTAL, 1 DISABLED,
3 NOT_FEASIBLE).

## Person detection on real photos

Penn-Fudan pedestrian set (University of Pennsylvania): 170 street photos, 423 people boxed by hand. Shipped YOLOX
models, the agent's threshold 0.45, one-to-one matching at IoU ≥ 0.5, person class only. The dataset is kept in the
git-ignored `local/eval/` and is not redistributed. This is a **public** source: it never changes a feature's status.

| Model | Variant | Found (recall) | Raw precision | Median time per image |
| --- | --- | --- | --- | --- |
| yolox_nano | original | 414/423 (97.9%) | 414/555 (74.6%) | 42 ms |
| yolox_nano | dark + noise | 401/423 (94.8%) | 84.8% | 40 ms |
| yolox_nano | blur | 409/423 (96.7%) | 79.6% | 41 ms |
| yolox_nano | low resolution (¼) | 403/423 (95.3%) | 80.4% | 45 ms |
| yolox_nano | JPEG quality 10 | 387/423 (91.5%) | 77.9% | 49 ms |
| yolox_s | original | 421/423 (99.5%) | 421/648 (65.0%) | 485 ms |
| yolox_s | dark + noise | 418/423 (98.8%) | 73.6% | 489 ms |
| yolox_s | blur | 421/423 (99.5%) | 72.7% | 504 ms |
| yolox_s | low resolution (¼) | 418/423 (98.8%) | 78.4% | 453 ms |
| yolox_s | JPEG quality 10 | 315/423 (74.5%) | 81.8% | 503 ms |

The dataset labels only clear, upright pedestrians ("objects not included … severe-occluded or very small"). In a
random sample of 40 "false positives" per model, judged by eye, 36/40 (nano) and 37/40 (s) were real people the
dataset does not label (sitting, on bicycles, partly hidden, in the background); the rest were partial boxes or too
blurred to judge. Counting those as correct gives an **estimated** precision of about 97% for both models. This is
an estimate from a 40-box sample, not a full relabelling.

Times were measured while another project's processes were using the CPU heavily, so they are slower than the
Phase 2 figures; the ratio (yolox_s about 11× slower) is the useful part.

**Decision:** this PC's agent config (`edge-agent/config.yaml`, not in git) was switched from yolox_s to yolox_nano.
New installs already use nano (`config.yaml.example`).

## Assistant and rule drafting on unseen questions

Two holdout sets were written on 27 December, each before its first run, in English, Tamil and Hindi, over the
same seeded shop as the Phase 6 and Phase 7 gates (`local/eval/`). The first set's failures were fixed by kind of
wording; the second set measures the result. Neither set is a measure of real owners' wording.

| Set | Built-in only | Built-in + qwen3:4b (hybrid) |
| --- | --- | --- |
| Assistant, holdout 1 (30), before fixes | 23/30 (77%), 0 invented numbers | 24/30 (80%), model answers 17–69 s each |
| Rules, holdout 1 (20), before fixes | 18/20 (90%) | 19/20 (95%) |
| Assistant, holdout 2 (30), after fixes, first run | **25/30 (83%)**, 0 invented numbers | not run |
| Rules, holdout 2 (20), after fixes, first run | **19/20 (95%)** | not run |

Frozen gate sets after all changes: assistant 50/50 and 30/30, rules 30/30 (840 events replayed, 0 alerts without a
matching rule) and 20/20, search 30/30, advisor 26/27 expected signals.

## Bugs found and fixed

1. **The local model was never reached (since Phase 10).** `search_events` declared its parameter as plain text;
   Ollama 0.40 answers HTTP 400 for the whole request, so hybrid and local mode silently used the built-in engine.
   Fixed; a test now checks every tool schema.
2. **A money question got the event total.** "How much did the shop earn today?" answered "Today: 9 events".
   "earn" is now a business word, and any "how much …" that names nothing CamTrack counts is refused.
3. **A question about a person's name drafted a rule.** Identity questions are now refused before rule routing.
4. **Wording misreads:** "came in" about alerts was read as footfall; "break-in" was not an intrusion; "how many
   cameras are connected" gave the add-camera guide; "the last thing detected", "haven't reviewed" and "what should
   I fix first" were not understood.
5. **Rules:** "half an hour" was read as an hour; Hindi and Tamil vehicle and place words (गाड़ी, गेट, रुके …) were
   not read, so the request was refused.
6. **Refusal replies on two paths lacked fields** the chat API returns everywhere else (found by the eval run).

Each fix has a test that fails on the old code and passes on the new.

## Still not measured

Event accuracy (intrusion, line counts, loitering, queues), false alerts per camera per day, real Telegram delivery,
plate reading (no reader installed), fire and fall detection, vehicle detection, and anything on a real camera.
These need labelled footage from a real shop or pilot (`docs/PILOT_RUNBOOK.md`).
