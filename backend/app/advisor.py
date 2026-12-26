"""Phase 8: the business advisor. Suggestions for this shop from its business type, its profile (goals and what
each camera sees) and its own records.

A suggestion is either based on the shop's records ('data') or on its business type and profile ('profile').
A data suggestion carries its evidence: each number in its text appears in an evidence item, and each evidence
item says how it was counted (event types, camera, local hours, period), so it can be recomputed. The text is
checked with the assistant's number check before it is returned; a suggestion whose text has an uncited number is
dropped (and counted in 'dropped_uncited'). Suggestions never create or change anything: a rule suggestion carries
a plain request ('draft_text') that the owner can send to the assistant, which shows a draft to confirm.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from backend.app import alerts as alert_engine
from backend.app import business_packs, metric_catalogue
from backend.app.assistant.grounding import unverified_numbers
from backend.app.extensions import db
from backend.app.models import AlertDelivery, AlertRule, Camera, Event, Organization, Zone

DAYS = 14
HEALTH = {"camera_health", "camera_dark_blocked", "camera_blurred", "camera_moved"}
DETECTIONS = {"intrusion", "after_hours", "line_cross", "loitering", "queue_surge", "queue_walkaway",
              "counter_unstaffed", "vehicle_gate_entry", "vehicle_gate_dwell"}
BUSY = {"line_cross", "loitering", "queue_surge", "vehicle_gate_entry"}  # people or vehicles present, not absent
GRACE = 30  # minutes either side of opening hours that never count as 'after closing' (staff arriving, last guests)
PACK_NOUN = {"retail": "shop", "restaurant": "restaurant", "clinic": "clinic", "warehouse": "warehouse",
             "factory": "factory"}
PRESENCE = {"intrusion", "after_hours", "line_cross", "loitering", "vehicle_gate_entry", "vehicle_gate_dwell"}
GOALS = {"security": "Security after hours", "queues": "Queues and waiting", "counter_staffing": "Counter staffing",
         "footfall": "Footfall and busy hours", "vehicles": "Vehicles at the gate", "safety": "Restricted areas",
         "camera_health": "Cameras always working"}
VIEWS = {"entrance": ("line",), "billing_counter": ("counter", "queue"), "queue": ("queue",),
         "store_room": ("intrusion",), "kitchen": ("intrusion",), "restricted_area": ("intrusion",),
         "gate": ("gate",), "loading_dock": ("intrusion",), "waiting_area": ("dwell",), "shop_floor": ("dwell",),
         "parking": ("gate",), "other": ()}
VIEW_LABEL = {"entrance": "the entrance", "billing_counter": "the billing counter", "queue": "the queue",
              "store_room": "a store room", "kitchen": "the kitchen", "restricted_area": "a restricted area",
              "gate": "the gate", "loading_dock": "the loading dock", "waiting_area": "the waiting area",
              "shop_floor": "the shop floor", "parking": "parking", "other": "something else"}
ZONE_WORD = {"line": "a counting line", "counter": "a counter zone", "queue": "a queue zone",
             "intrusion": "a watched area", "gate": "a gate zone", "dwell": "a zone for how long people stay"}
FIX = {"camera_blurred": "Clean the lens and refocus the camera; a blurred picture misses people.",
       "camera_dark_blocked": "Check the camera's infrared (IR) and the lighting, and that nothing covers it.",
       "camera_moved": "Tighten the camera's mount and check its view; then redraw its zones if the view changed.",
       "camera_health": "Check the camera's picture on the Live page."}
HEALTH_WORD = {"camera_blurred": "blurred-picture", "camera_dark_blocked": "dark or blocked",
               "camera_moved": "camera-moved", "camera_health": "picture-problem"}


def _hm(value: str) -> int:
    h, m = str(value).split(":")
    return int(h) * 60 + int(m)


def is_open(local: datetime, oh: dict[str, Any]) -> bool:
    days = oh.get("days") or list(range(7))
    start, end = _hm(oh["start"]), _hm(oh["end"])
    m, day = local.hour * 60 + local.minute, local.weekday()
    if start < end:
        return day in days and start <= m < end
    return (day in days and m >= start) or ((day - 1) % 7 in days and m < end)


def closed_for_sure(local: datetime, oh: dict[str, Any], grace: int = GRACE) -> bool:
    """Closed now and also `grace` minutes before and after: so closing-time and opening-time traffic is normal."""
    pad = timedelta(minutes=grace)
    return not (is_open(local, oh) or is_open(local - pad, oh) or is_open(local + pad, oh))


def _hh(h: int) -> str:
    return f"{h % 24:02d}:00"


def peak_window(by_hour: Counter) -> tuple[int, int, int]:
    """(start hour, end hour, count): the top hour, joined with its busier neighbour if that is at least 80% as
    busy (so a two-hour rush is reported as one window)."""
    top = max(range(24), key=lambda h: (by_hour[h], -h))
    prev_, next_ = by_hour[(top - 1) % 24], by_hour[(top + 1) % 24]
    if max(prev_, next_) >= 0.8 * by_hour[top] and max(prev_, next_) > 0:
        start = top if next_ >= prev_ else (top - 1) % 24
        return start, start + 2, by_hour[start % 24] + by_hour[(start + 1) % 24]
    return top, top + 1, by_hour[top]


class _Shop:
    def __init__(self, org_id: int, now: Optional[datetime], days: int):
        self.org = db.session.get(Organization, org_id)
        self.tz = alert_engine.org_zone(self.org)
        self.now = now or alert_engine.utcnow()
        self.since = self.now - timedelta(days=days)
        self.days = days
        self.cameras = Camera.query.filter_by(organization_id=org_id).order_by(Camera.id).all()
        self.cam = {c.id: c for c in self.cameras}
        self.zones = Zone.query.filter_by(organization_id=org_id).all()
        self.rules = AlertRule.query.filter_by(organization_id=org_id).order_by(AlertRule.id).all()
        self.events = (Event.query.filter(Event.organization_id == org_id, Event.occurred_at >= self.since,
                                          Event.occurred_at < self.now).all())
        self.deliveries = (AlertDelivery.query.filter(AlertDelivery.organization_id == org_id,
                                                      AlertDelivery.kind == "alert",
                                                      AlertDelivery.created_at >= self.since,
                                                      AlertDelivery.created_at < self.now).all())
        self.oh = dict((self.org.opening_hours if self.org else None) or {})
        if not (self.oh.get("start") and self.oh.get("end")):
            self.oh = {}
        self.profile = dict((self.org.business_profile if self.org else None) or {})
        self.usable = alert_engine._usable_channels(org_id)

    def local(self, dt: datetime) -> datetime:
        return dt.replace(tzinfo=timezone.utc).astimezone(self.tz)

    def by_hour(self, types: set[str], cam_id: Optional[int] = None) -> Counter:
        c: Counter = Counter()
        for e in self.events:
            if e.type in types and (cam_id is None or e.camera_id == cam_id):
                c[self.local(e.occurred_at).hour] += 1
        return c

    def enabled_rule_for(self, kinds: set[str], schedule_kind: Optional[str] = None) -> Optional[AlertRule]:
        for r in self.rules:
            if not r.enabled or r.is_default:
                continue
            if "*" not in (r.event_types or []) and not kinds & set(r.event_types or []):
                continue
            if schedule_kind == "closed" and self.oh:
                s = r.schedule_json or {}
                if s and s.get("start") != self.oh["end"]:
                    continue
            return r
        return None


def _s(sid: str, signal: str, kind: str, title: str, text: str, priority: int, basis: str = "data",
       subject: str = "", evidence: Optional[list] = None, draft_text: Optional[str] = None,
       link: Optional[dict] = None) -> dict[str, Any]:
    return {"id": sid, "signal": signal, "kind": kind, "title": title, "text": text, "priority": priority,
            "basis": basis, "subject": subject, "evidence": evidence or [], "draft_text": draft_text,
            "link": link}


def _ev(label: str, value: Any, query: dict[str, Any], href: Optional[str] = None) -> dict[str, Any]:
    return {"label": label, "value": value, "query": query, "href": href}


def _days_ev(shop: _Shop) -> dict[str, Any]:
    return _ev("Days looked at", shop.days, {"days": shop.days})


def suggest(org_id: int, now: Optional[datetime] = None, days: int = DAYS) -> dict[str, Any]:
    shop = _Shop(org_id, now, days)
    out: list[dict[str, Any]] = []
    btype = business_packs.pack_key(shop.org.business_type if shop.org else None)
    events_href = "/events"

    # -- setup blockers -----------------------------------------------------------------------------------------
    if not shop.usable:
        out.append(_s("no_channel", "no_channel", "setup", "Nobody is told about alerts yet",
                      "No alert channel is ready, so alerts are only saved on the Events page. Connect Telegram, "
                      "email or this browser in Settings.", 100, basis="profile",
                      link={"label": "Open Settings", "href": "/settings"}))
    if not shop.oh:
        out.append(_s("opening_hours", "opening_hours", "setup", "Set your opening hours",
                      "With opening hours set, I can tell activity after closing apart from normal business, and "
                      "rules can run only while you are open.", 88, basis="profile",
                      link={"label": "Open Settings", "href": "/settings"}))

    # -- after-hours activity, per camera -------------------------------------------------------------------------
    if shop.oh:
        per_cam: dict[int, list[Event]] = defaultdict(list)
        for e in shop.events:
            if e.type in PRESENCE and closed_for_sure(shop.local(e.occurred_at), shop.oh):
                per_cam[e.camera_id].append(e)
        for cam_id, evs in sorted(per_cam.items(), key=lambda kv: -len(kv[1])):
            if len(evs) < 3 or cam_id not in shop.cam:
                continue
            cam = shop.cam[cam_id]
            hours = Counter(shop.local(e.occurred_at).hour for e in evs)
            h1, h2, _ = peak_window(hours)
            kinds = sorted({e.type for e in evs})
            covered = shop.enabled_rule_for(set(kinds), "closed")
            text = (f"{len(evs)} detections on {cam.name} while you were closed in the last {shop.days} days "
                    f"(not counting {GRACE} minutes either side of opening hours), "
                    f"most between {_hh(h1)} and {_hh(h2)}.")
            if covered:
                text += f" Your rule “{covered.name}” covers this; check its alerts are reaching you."
            else:
                text += " A rule for after closing would tell you as it happens."
            zone = next((z for z in shop.zones if z.camera_id == cam_id and z.type in ("intrusion", "gate")), None)
            place = zone.name if zone else cam.name
            vehicle = any(k.startswith("vehicle") for k in kinds)
            draft = None if covered else (f"Tell me if a vehicle comes to the {place} when the shop is closed" if
                                         vehicle and not zone or (zone and zone.type == "gate")
                                         else f"Tell me if anyone enters the {place} when the shop is closed")
            out.append(_s(f"after_hours:{cam_id}", "after_hours_activity", "rule",
                          f"Activity after closing on {cam.name}", text, 90, subject=cam.name,
                          evidence=[_ev(f"Detections on {cam.name} outside opening hours", len(evs),
                                        {"types": sorted(PRESENCE), "camera_id": cam_id, "outside_opening": True,
                                         "grace_minutes": GRACE},
                                        f"{events_href}?camera={cam_id}"),
                                    _ev("Busiest hours after closing", f"{_hh(h1)}–{_hh(h2)}",
                                        {"types": sorted(PRESENCE), "camera_id": cam_id, "outside_opening": True,
                                         "grace_minutes": GRACE, "peak": True}),
                                    _days_ev(shop)],
                          draft_text=draft))

    # -- rules: noisy, silent, held back --------------------------------------------------------------------------
    ev_by_id = {e.id: e for e in shop.events}
    by_rule: dict[int, set[int]] = defaultdict(set)
    held: Counter = Counter()
    for d in shop.deliveries:
        if d.rule_id is None:
            continue
        if d.event_id in ev_by_id:
            by_rule[d.rule_id].add(d.event_id)
        if d.status == "suppressed" and d.reason == "quiet_hours":
            held[d.rule_id] += 1
    for rule in shop.rules:
        evs = [ev_by_id[i] for i in by_rule.get(rule.id, ())]
        rated = [e for e in evs if e.feedback in ("up", "down")]
        false = [e for e in rated if e.feedback == "down"]
        if len(rated) >= 5 and len(false) / len(rated) >= 0.5:
            heuristic = bool(set(rule.event_types or []) & {"fire_smoke_experimental", "fall_assistive_experimental"})
            text = (f"{len(false)} of the {len(rated)} alerts you rated from “{rule.name}” in the last {shop.days} "
                    "days were false alarms.")
            text += (" It uses an experimental colour or shape check, not a tested detector: turn it off unless "
                     "you want to keep testing it." if heuristic else
                     " Check its zone covers only the area that matters, or give it a longer limit or quieter "
                     "hours.")
            out.append(_s(f"noisy:{rule.id}", "noisy_rule", "review", f"“{rule.name}” sends mostly false alarms",
                          text, 85, subject=rule.name,
                          evidence=[_ev("Alerts you rated", len(rated), {"rule_id": rule.id, "rated": True}),
                                    _ev("Rated false alarm", len(false), {"rule_id": rule.id, "feedback": "down"}),
                                    _days_ev(shop)],
                          draft_text=f"Turn off the {rule.name}" if heuristic else None,
                          link={"label": "Open Rules", "href": "/rules"}))
        if held[rule.id] >= 3:
            out.append(_s(f"held:{rule.id}", "held_back_quiet", "review",
                          f"“{rule.name}” alerts held back at night",
                          f"{held[rule.id]} alerts from “{rule.name}” were held back by your quiet hours in the last "
                          f"{shop.days} days. If you want them at night, tick “also send during quiet hours” on "
                          "the rule.", 70, subject=rule.name,
                          evidence=[_ev("Held back by quiet hours", held[rule.id],
                                        {"rule_id": rule.id, "status": "suppressed", "reason": "quiet_hours"}),
                                    _days_ev(shop)],
                          link={"label": "Open Rules", "href": "/rules"}))
    from backend.app.assistant.rule_draft import ZONE_TYPES
    for rule in shop.rules:
        if not rule.enabled or rule.is_default or "*" in (rule.event_types or []):
            continue
        kinds = set(rule.event_types or [])
        matched = [e for e in shop.events if alert_engine.matches(rule, e)]
        if matched:
            continue
        need = {t for k in kinds for t in ZONE_TYPES.get(k, ())}
        if need and not any(z.type in need for z in shop.zones):
            word = ZONE_WORD.get(sorted(need)[0], "a zone")
            fresh = rule.created_at and rule.created_at > shop.since
            text = ((f"“{rule.name}” can't fire yet" if fresh else
                     f"“{rule.name}” had 0 matching events in the last {shop.days} days, and it can't fire yet")
                    + f": no camera has {word} drawn. Draw one on the camera that sees it, or turn the rule off.")
            out.append(_s(f"silent:{rule.id}", "silent_rule", "setup", f"“{rule.name}” can never fire",
                          text, 80, subject=rule.name,
                          evidence=[_ev("Matching events", 0, {"rule_id": rule.id, "matches": True}),
                                    _days_ev(shop)],
                          link={"label": "Open Cameras", "href": "/sites"}))

    # -- cameras: picture problems, no zones ------------------------------------------------------------------------
    for cam in shop.cameras:
        notes = Counter(e.type for e in shop.events if e.camera_id == cam.id and e.type in HEALTH)
        if sum(notes.values()) >= 3:
            kind, n = notes.most_common(1)[0]
            out.append(_s(f"camera:{cam.id}", "camera_problem", "placement", f"Fix {cam.name}'s picture",
                          f"{cam.name} had {n} {HEALTH_WORD[kind]} notices in the last {shop.days} days. "
                          f"{FIX[kind]}", 75, subject=cam.name,
                          evidence=[_ev(f"{HEALTH_WORD[kind].capitalize()} notices on {cam.name}", n,
                                        {"types": [kind], "camera_id": cam.id}, f"{events_href}?camera={cam.id}"),
                                    _days_ev(shop)],
                          link={"label": "Open Live", "href": "/live"}))
        if not any(z.camera_id == cam.id for z in shop.zones):
            view = (shop.profile.get("camera_views") or {}).get(cam.name)
            types = VIEWS.get(view or "", ())
            if types:
                what = " and ".join(ZONE_WORD[t] for t in types)
                text = (f"{cam.name} has 0 zones, so zone-based measurements are not configured yet. You said it sees "
                        f"{VIEW_LABEL[view]}: draw {what} on it.")
            else:
                text = f"{cam.name} has 0 zones, so zone-based measurements are not configured yet. Draw a zone for what it should watch."
            out.append(_s(f"zone_missing:{cam.id}", "zone_missing", "setup", f"Draw a zone on {cam.name}", text, 55,
                          subject=cam.name,
                          evidence=[_ev(f"Zones on {cam.name}", 0, {"zones_on_camera": cam.id})],
                          link={"label": "Open Cameras", "href": "/sites"}))

    # -- service patterns ------------------------------------------------------------------------------------------
    def window_suggestion(signal: str, types: set[str], minimum: int, title: str, text_fn, priority: int,
                          rule_kinds: set[str], draft_text: Optional[str]) -> None:
        hours = shop.by_hour(types)
        total = sum(hours.values())
        if total < minimum:
            return
        h1, h2, n = peak_window(hours)
        has_rule = shop.enabled_rule_for(rule_kinds) is not None
        out.append(_s(signal, signal, "rule" if not has_rule and draft_text else "insight",
                      title.format(w=f"{_hh(h1)}–{_hh(h2)}"),
                      text_fn(n, total, _hh(h1), _hh(h2), has_rule), priority,
                      evidence=[_ev(f"{', '.join(metric_catalogue.label(t) for t in sorted(types))} "
                                    f"{_hh(h1)}–{_hh(h2)}", n, {"types": sorted(types), "hours": [h1, h2]},
                                    "/reports?period=week"),
                                _ev("All of them", total, {"types": sorted(types)}), _days_ev(shop)],
                      draft_text=None if has_rule else draft_text))

    def zone_name(ztype: str, fallback: str) -> str:
        z = next((z for z in shop.zones if z.type == ztype), None)
        return z.name if z else fallback

    counter, queue = zone_name("counter", "billing counter"), zone_name("queue", "queue")
    window_suggestion(
        "counter_gap", {"counter_unstaffed"}, 5, "Counter left empty around {w}",
        lambda n, t, a, b, r: (f"{n} of {t} empty-counter alerts in the last {shop.days} days were between {a} and "
                               f"{b}. Plan cover for the counter then, for example by moving a break."
                               + ("" if r else " A rule can tell you when it happens.")),
        65, {"counter_unstaffed"},
        f"Tell me if the {counter} is empty for 5 minutes during opening hours" if shop.oh else
        f"Tell me if the {counter} is empty for 5 minutes")
    window_suggestion(
        "queue_peak", {"queue_surge"}, 5, "Queues build up around {w}",
        lambda n, t, a, b, r: (f"{n} of {t} long-queue alerts in the last {shop.days} days were between {a} and {b}. "
                               "Open a second counter or add a hand then."
                               + ("" if r else " A rule can tell you when the queue gets long.")),
        60, {"queue_surge"}, f"Tell me if the {queue} has more than 3 people during opening hours" if shop.oh else
        f"Tell me if the {queue} has more than 3 people")
    window_suggestion(
        "gate_dwell", {"vehicle_gate_dwell"}, 5, "Vehicles wait at the gate around {w}",
        lambda n, t, a, b, r: (f"{n} of {t} long vehicle waits at the gate in the last {shop.days} days were between "
                               f"{a} and {b}. Have the dock team ready then."
                               + ("" if r else " A rule can tell you when a vehicle waits too long.")),
        60, {"vehicle_gate_dwell"}, "Tell me if a vehicle waits at the gate for more than 15 minutes")

    # busiest hours: door crossings if counted, else vehicles, else all detections. A second, separate rush at
    # least 80% as big (a factory's shift start and end) is named too, so neither is dropped by chance.
    for types, unit in (({"line_cross"}, "door-line crossings"), ({"vehicle_gate_entry"}, "vehicles at the gate"),
                        (BUSY, "detections of people or vehicles")):
        hours = shop.by_hour(types)
        total = sum(hours.values())
        if total < 30:
            continue
        h1, h2, n = peak_window(hours)
        windows = [(h1, h2, n)]
        near = {h % 24 for h in range(h1 - 1, h2 + 1)}  # the first window and one hour either side
        rest = Counter({h: c for h, c in hours.items() if h not in near})
        if sum(rest.values()):
            g1, g2, m = peak_window(rest)
            if m >= 0.8 * n:
                windows.append((g1, g2, m))
        windows.sort()
        span = " and ".join(f"{_hh(a)}–{_hh(b)}" for a, b, _ in windows)
        both = sum(c for _, _, c in windows)
        share = round(100 * both / total)
        evidence = [_ev(f"{unit.capitalize()} {_hh(a)}–{_hh(b)}", c, {"types": sorted(types), "hours": [a, b]},
                        "/reports?period=week") for a, b, c in windows]
        if len(windows) == 2:
            evidence.append(_ev("Both busy times together", both, {"types": sorted(types), "hours_sum": True}))
        evidence += [_ev(f"All {unit}", total, {"types": sorted(types)}),
                     _ev("Share", f"{share}%", {"share": True}), _days_ev(shop)]
        times = "times are" if len(windows) == 2 else "time is"
        between = " and ".join(f"between {_hh(a)} and {_hh(b)}" for a, b, _ in windows)
        out.append(_s("busiest_hours", "busiest_hours", "insight", f"Your busiest {times} {span}",
                      f"{both} of {total} {unit} in the last {shop.days} days ({share}%) were {between}. "
                      "Plan staff and deliveries around it.", 50, evidence=evidence,
                      link={"label": "Open Reports", "href": "/reports?period=week"}))
        break

    # -- profile-based ----------------------------------------------------------------------------------------------
    if btype and (not business_packs.applied(org_id, btype) or
                  any(r["status"] == "add" for r in business_packs.preview(org_id, btype)["rules"])):
        pk = business_packs.PACKS[btype]
        noun = PACK_NOUN[btype]
        out.append(_s(f"pack:{btype}", "pack", "pack", f"Turn on the {noun} pack",
                      f"The pack adds the usual rules for a {noun} and lists the zones to draw and where to point "
                      "cameras. You see everything before anything is added, and it can be undone.",
                      40, basis="profile", subject=btype, link={"label": "See the pack", "href": "/suggestions#pack"}))
    if btype == "clinic" and shop.org and not shop.org.privacy_blur_default:
        out.append(_s("privacy_blur", "privacy", "setup", "Turn on face blur",
                      "For a clinic, keep faces blurred in snapshots, clips and live view (Settings).", 45,
                      basis="profile", link={"label": "Open Settings", "href": "/settings"}))
    if "camera_health" in (shop.profile.get("goals") or []) and not shop.enabled_rule_for(HEALTH):
        out.append(_s("health_rule", "goal_rule", "rule", "Get told when a camera stops seeing",
                      "You said cameras always working matters. A rule for picture problems tells you when a "
                      "camera turns dark, blurred or is moved.", 42, basis="profile",
                      draft_text="Tell me if any camera is covered or goes dark"))

    # Owner goals influence which findings are surfaced first, without rewriting the measured evidence.
    goal_signals = {"security": {"after_hours_activity"}, "queues": {"queue_peak"},
                    "counter_staffing": {"counter_gap"}, "footfall": {"busiest_hours"},
                    "vehicles": {"gate_dwell", "busiest_hours"}, "safety": {"after_hours_activity"},
                    "camera_health": {"camera_problem"}}
    selected = set(shop.profile.get("goals") or [])
    for suggestion in out:
        if any(suggestion["signal"] in goal_signals.get(goal, set()) for goal in selected):
            suggestion["priority"] += 5

    # -- check every suggestion's numbers: a data suggestion's against its own evidence, a profile one's against
    # nothing. Numbers inside names (the subject, quoted rule names, camera and zone names) are labels, not claims.
    names = [c.name for c in shop.cameras] + [r.name for r in shop.rules] + [z.name for z in shop.zones]
    kept, dropped = [], []
    for s in out:
        text = s["title"] + " " + s["text"]
        labels = " ".join([s["subject"]] + re.findall(r"“([^”]*)”", text) + [n for n in names if n in text])
        bad = unverified_numbers(text, [s["evidence"]] if s["basis"] == "data" else [], labels)
        (dropped if bad else kept).append({**s, "uncited": bad} if bad else s)
    kept.sort(key=lambda s: -s["priority"])
    return {"suggestions": kept, "dropped_uncited": len(dropped), "dropped": [d["id"] for d in dropped], "business_type": btype, "days": shop.days,
            "profile": shop.profile, "generated_at": shop.now.isoformat() + "Z",
            "period_start": shop.since.isoformat() + "Z", "event_count": len(shop.events)}
