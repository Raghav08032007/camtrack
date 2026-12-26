"""Plain-language event search that shows its working.

A question such as "trucks at the gate yesterday after 8pm" becomes plain filters (time range, what happened,
camera, severity, rating, plate). Every filter it used is returned as a chip the owner can read, and every word it
could not use is returned too, so a search never silently guesses. Nothing leaves the server: no AI model is
called. English, Tamil and Hindi words for the common cases.

Precision is measured two ways: a labelled query set in tests (synthetic events, a unit-level check), and the
owner's own "right result / wrong result" marks on real events (search_feedback).
"""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta, timezone
from typing import Any, Optional

from backend.app.alerts import org_zone
from backend.app.event_search import label_for
from backend.app.extensions import db
from backend.app.models import Camera, Event, Organization, Zone
from edge_core.plates import best_match, normalise as plate_norm, repair as plate_repair

MAX_SCAN = 5000  # events read for the in-memory filters (zone, plate, keyword, vehicle kind)
MAX_RESULTS = 200

INTRUDER = ["intrusion", "after_hours"]
VEHICLE = ["vehicle_gate_entry", "vehicle_gate_dwell"]
CAMERA_PROBLEMS = ["camera_health", "camera_dark_blocked", "camera_blurred", "camera_moved"]

# phrase -> event types. Longer phrases are tried first, and a matched phrase is used up.
TYPE_PHRASES: list[tuple[str, list[str]]] = [
    # after hours
    ("after hours", ["after_hours"]), ("after-hours", ["after_hours"]), ("after closing", ["after_hours"]),
    ("night entry", ["after_hours"]), ("night entries", ["after_hours"]), ("night movement", ["after_hours"]),
    ("when closed", ["after_hours"]), ("closed hours", ["after_hours"]),
    ("அடைத்த பின்", ["after_hours"]), ("बंद होने के बाद", ["after_hours"]),
    # people in a watched area
    ("intrusion", ["intrusion"]), ("intrusions", ["intrusion"]), ("watched area", ["intrusion"]),
    ("intruder", INTRUDER), ("intruders", INTRUDER), ("trespass", INTRUDER), ("trespassing", INTRUDER),
    ("break-in", INTRUDER), ("break in", INTRUDER), ("burglar", INTRUDER), ("someone entered", INTRUDER),
    ("ஊடுருவல்", INTRUDER), ("घुसपैठ", INTRUDER),
    # counter
    ("nobody at the counter", ["counter_unstaffed"]), ("no one at the counter", ["counter_unstaffed"]),
    ("counter empty", ["counter_unstaffed"]), ("empty counter", ["counter_unstaffed"]),
    ("counter was empty", ["counter_unstaffed"]), ("counter left", ["counter_unstaffed"]),
    ("unstaffed", ["counter_unstaffed"]), ("no staff", ["counter_unstaffed"]),
    ("கவுண்டரில் யாரும் இல்லை", ["counter_unstaffed"]), ("काउंटर खाली", ["counter_unstaffed"]),
    # queue
    ("left the queue", ["queue_walkaway"]), ("walked away", ["queue_walkaway"]), ("walk away", ["queue_walkaway"]),
    ("walkaway", ["queue_walkaway"]), ("long line", ["queue_surge"]), ("queue", ["queue_surge"]),
    ("queues", ["queue_surge"]), ("வரிசை", ["queue_surge"]), ("कतार", ["queue_surge"]), ("लाइन", ["queue_surge"]),
    # crossings
    ("crossed the line", ["line_cross"]), ("cross the line", ["line_cross"]), ("counting line", ["line_cross"]),
    ("line cross", ["line_cross"]), ("crossing", ["line_cross"]), ("crossings", ["line_cross"]),
    ("footfall", ["line_cross"]), ("came in", ["line_cross"]), ("went in", ["line_cross"]),
    # waiting around
    ("waiting too long", ["loitering"]), ("hanging around", ["loitering"]), ("loitering", ["loitering"]),
    ("loiter", ["loitering"]), ("lingering", ["loitering"]), ("dwell", ["loitering", "vehicle_gate_dwell"]),
    # vehicles
    ("watch list", ["vehicle_watchlist_match"]), ("watchlist", ["vehicle_watchlist_match"]),
    ("vehicle", VEHICLE), ("vehicles", VEHICLE), ("car", VEHICLE), ("cars", VEHICLE), ("truck", VEHICLE),
    ("trucks", VEHICLE), ("lorry", VEHICLE), ("lorries", VEHICLE), ("van", VEHICLE), ("vans", VEHICLE),
    ("tempo", VEHICLE), ("bike", VEHICLE), ("bikes", VEHICLE), ("scooter", VEHICLE), ("motorcycle", VEHICLE),
    ("two-wheeler", VEHICLE), ("bus", VEHICLE), ("plate", VEHICLE), ("number plate", VEHICLE),
    ("வாகனம்", VEHICLE), ("வண்டி", VEHICLE), ("गाड़ी", VEHICLE), ("वाहन", VEHICLE), ("ट्रक", VEHICLE),
    # camera picture problems
    ("camera problem", CAMERA_PROBLEMS), ("camera problems", CAMERA_PROBLEMS), ("picture problem", CAMERA_PROBLEMS),
    ("dark", ["camera_dark_blocked"]), ("blocked", ["camera_dark_blocked"]), ("covered", ["camera_dark_blocked"]),
    ("blurred", ["camera_blurred"]), ("blurry", ["camera_blurred"]), ("blur", ["camera_blurred"]),
    ("out of focus", ["camera_blurred"]), ("camera moved", ["camera_moved"]), ("camera was moved", ["camera_moved"]),
    ("shifted", ["camera_moved"]),
    # experimental hints
    ("smoke", ["fire_smoke_experimental"]), ("fire", ["fire_smoke_experimental"]),
    ("fall", ["fall_assistive_experimental"]), ("fell", ["fall_assistive_experimental"]),
    ("spill", ["spill_experimental"]), ("helmet", ["ppe_violation_experimental"]),
    ("safety gear", ["ppe_violation_experimental"]), ("ppe", ["ppe_violation_experimental"]),
    ("test alert", ["test_alert"]),
]
TYPE_PHRASES.sort(key=lambda p: -len(p[0]))

VEHICLE_KIND = {"car": "car", "cars": "car", "truck": "truck", "trucks": "truck", "lorry": "truck",
                "lorries": "truck", "ட்ரக்": "truck", "ट्रक": "truck", "bike": "motorcycle", "bikes": "motorcycle",
                "scooter": "motorcycle", "motorcycle": "motorcycle", "two-wheeler": "motorcycle", "bus": "bus"}

SEVERITY_PHRASES = [("high severity", ["high", "critical"]), ("critical", ["critical", "high"]),
                    ("urgent", ["high", "critical"]), ("serious", ["high", "critical"]),
                    ("important", ["high", "critical"]), ("high", ["high", "critical"]),
                    ("medium", ["medium"]), ("low severity", ["low"])]
FEEDBACK_PHRASES = [("false alarms", "down"), ("false alarm", "down"), ("rated wrong", "down"),
                    ("wrong alerts", "down"), ("marked wrong", "down"), ("rated correct", "up"),
                    ("marked correct", "up"), ("marked useful", "up"), ("not rated", "unrated"),
                    ("unrated", "unrated")]

STOP = {
    "a", "an", "the", "any", "all", "show", "me", "find", "search", "look", "for", "list", "give", "get", "what",
    "when", "where", "which", "who", "how", "many", "much", "was", "were", "is", "are", "be", "been", "did", "do",
    "does", "has", "have", "had", "there", "their", "it", "its", "of", "on", "in", "at", "to", "from", "by", "near",
    "around", "with", "and", "or", "not", "no", "my", "our", "shop", "store", "events", "event", "alerts", "alert",
    "clips", "clip", "happened", "happen", "anything", "something", "someone", "anyone", "people", "person",
    "camera", "cameras", "cam", "please", "can", "you", "i", "we", "see", "seen", "this", "that", "these", "those",
    "arrive", "arrived", "arriving", "stop", "stopped", "stops", "come", "came", "enter", "entered", "number",
    "about", "between", "and", "time", "times", "today's", "only", "just", "some", "let", "know", "tell",
    "என்ன", "நடந்தது", "காட்டு", "क्या", "हुआ", "दिखाओ", "में", "पर", "को", "की", "का", "के",
}

PART_OF_DAY = [  # word -> (start hour, end hour); night runs past midnight
    ("morning", (6, 12)), ("afternoon", (12, 17)), ("evening", (17, 21)), ("night", (21, 30)),
    ("காலை", (6, 12)), ("மதியம்", (12, 17)), ("மாலை", (17, 21)), ("இரவு", (21, 30)),
    ("सुबह", (6, 12)), ("दोपहर", (12, 17)), ("शाम", (17, 21)), ("रात", (21, 30)),
]
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                       "nov", "dec"], 1)}

SUFFIX_RX = re.compile(r"\b(?:ending(?: in| with)?|ends with|number)\s+(\d{3,4})\b")
HOUR = r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?"


def _consume(text: str, phrase: str) -> tuple[str, bool]:
    if re.search(r"[a-z]", phrase):
        rx = re.compile(r"(?<![\w-])" + re.escape(phrase) + r"(?![\w-])")
    else:  # Tamil/Hindi: no reliable word boundaries
        rx = re.compile(re.escape(phrase))
    new, n = rx.subn(" ", text)
    return new, n > 0


def _hour(h: str, m: Optional[str], ampm: Optional[str], evening_hint: bool) -> Optional[time]:
    hour, minute = int(h), int(m or 0)
    if minute > 59:
        return None
    if ampm:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if ampm.startswith("p") else 0)
    elif m is None and (1 <= hour <= 6 or (evening_hint and 7 <= hour <= 11)):
        hour += 12  # "after 8" in a question about the evening means 8 pm; shops rarely mean 3 am
    if hour > 23:
        return None
    return time(hour, minute)


def parse_time(text: str, now: datetime) -> tuple[str, Optional[datetime], Optional[datetime], list[str]]:
    """Find time words. now is local and aware. Returns (text with time words removed, start, end, labels)."""
    labels: list[str] = []
    today = datetime.combine(now.date(), time(0), now.tzinfo)
    day: Optional[datetime] = None
    start: Optional[datetime] = None
    end: Optional[datetime] = None

    m = re.search(r"\b(?:last|past)\s+(\d{1,3})\s*(minutes?|mins?|hours?|hrs?|days?)\b", text)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        delta = timedelta(minutes=n) if unit.startswith("m") else timedelta(hours=n) if unit.startswith("h") \
            else timedelta(days=n)
        text = text.replace(m.group(0), " ")
        return text, now - delta, now, [f"last {n} {unit}"]
    for phrase, delta, label in (("last hour", timedelta(hours=1), "last hour"),
                                 ("past hour", timedelta(hours=1), "last hour")):
        text, hit = _consume(text, phrase)
        if hit:
            return text, now - delta, now, [label]

    text, hit = _consume(text, "last night")
    if hit:
        return text, today - timedelta(hours=6), today + timedelta(hours=6), ["last night (6 pm to 6 am)"]
    for phrase, monday_offset, label in (("this week", 0, "this week"), ("last week", 7, "last week")):
        text, hit = _consume(text, phrase)
        if hit:
            monday = today - timedelta(days=today.weekday() + monday_offset)
            return text, monday, (monday + timedelta(days=7)) if monday_offset else now, [label]

    for words, offset, label in ((("yesterday", "நேற்று", "कल"), -1, "yesterday"),
                                 (("today", "இன்று", "आज"), 0, "today"),
                                 (("tonight",), 0, "tonight")):
        for w in words:
            text, hit = _consume(text, w)
            if hit:
                day = today + timedelta(days=offset)
                labels.append(label)
                if label == "tonight":
                    start, end = today + timedelta(hours=18), now
                break
        if day is not None:
            break
    if day is None:
        for i, name in enumerate(WEEKDAYS):
            text, hit = _consume(text, name)
            if hit:
                back = (today.weekday() - i) % 7
                day = today - timedelta(days=back)
                labels.append(f"{name.capitalize()} {day.strftime('%d %b')}")
                break
    if day is None:
        m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
        dm = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", text)
        md = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\b", text)
        try:
            if m:
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                found = m
            elif dm or md:
                found = dm or md
                d, mo = (int(dm.group(1)), MONTHS[dm.group(2)]) if dm else (int(md.group(2)), MONTHS[md.group(1)])
                y = now.year if (mo, d) <= (now.month, now.day) else now.year - 1  # a past date
            else:
                found = None
            if found:
                day = datetime(y, mo, d, tzinfo=now.tzinfo)
                text = text.replace(found.group(0), " ")
                labels.append(day.strftime("%d %b %Y"))
        except (ValueError, KeyError):
            pass

    part = None
    for word, hours in PART_OF_DAY:
        text, hit = _consume(text, word)
        if hit:
            part = (word, hours)
            break
    evening_hint = part is not None and part[1][0] >= 17
    between = re.search(r"\b(?:between|from)\s+" + HOUR + r"\s+(?:and|to|-)\s+" + HOUR, text)
    after = re.search(r"\b(?:after|since)\s+" + HOUR, text)
    before = re.search(r"\b(?:before|until|till)\s+" + HOUR, text)
    base = day if day is not None else today
    if between:
        t1 = _hour(between.group(1), between.group(2), between.group(3) or between.group(6), evening_hint)
        t2 = _hour(between.group(4), between.group(5), between.group(6), evening_hint)
        if t1 and t2:
            start = datetime.combine(base.date(), t1, now.tzinfo)
            end = datetime.combine(base.date(), t2, now.tzinfo)
            if end <= start:
                end += timedelta(days=1)
            text = text.replace(between.group(0), " ")
            labels.append(f"{t1.strftime('%H:%M')} to {t2.strftime('%H:%M')}")
    else:
        if after:
            t1 = _hour(after.group(1), after.group(2), after.group(3), evening_hint)
            if t1:
                start = datetime.combine(base.date(), t1, now.tzinfo)
                text = text.replace(after.group(0), " ")
                labels.append(f"after {t1.strftime('%H:%M')}")
        if before:
            t2 = _hour(before.group(1), before.group(2), before.group(3), evening_hint)
            if t2:
                end = datetime.combine(base.date(), t2, now.tzinfo)
                text = text.replace(before.group(0), " ")
                labels.append(f"before {t2.strftime('%H:%M')}")
    if part and start is None and end is None:
        h1, h2 = part[1]
        pday = base
        if day is None and datetime.combine(today.date(), time(h1), now.tzinfo) > now:
            pday = today - timedelta(days=1)  # "evening" asked in the morning means last evening
        start = pday + timedelta(hours=h1)
        end = pday + timedelta(hours=h2)
        labels.append(f"{part[0]} ({h1:02d}:00 to {h2 % 24:02d}:00)")
    if day is None and start is not None and start > now:
        start -= timedelta(days=1)  # "after 8 pm" asked in the morning means last night
        if end is not None:
            end -= timedelta(days=1)
    if day is not None:
        if start is None:
            start = day
        if end is None:
            end = day + timedelta(days=1)
    if end is not None and start is None:
        start = today
    if start is not None and end is None:
        end = now if start <= now else start + timedelta(days=1)
    return text, start, end, labels


def find_plate(raw: str) -> Optional[tuple[list[str], dict[str, Any]]]:
    """A plate typed in the question, spaced or not, with look-alike characters allowed ("TN45A81234")."""
    toks = re.findall(r"[A-Za-z0-9]+", raw or "")
    best = None
    for i in range(len(toks)):
        for j in range(min(len(toks), i + 4), i, -1):
            joined = "".join(toks[i:j]).upper()
            digits = sum(ch.isdigit() for ch in joined)
            if not 6 <= len(joined) <= 11 or digits < 3 or digits == len(joined):
                continue
            fixed = plate_repair(joined)
            if fixed["valid"] and (best is None or len(joined) > len("".join(best[0]))):
                best = (toks[i:j], fixed)
    return best


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^\w\-]+", text) if t and t not in STOP and not t.isdigit() and len(t) >= 2]


def parse(question: str, org_id: int, now_utc: Optional[datetime] = None,
          camera_scope: Optional[list[int]] = None) -> dict[str, Any]:
    """Turn a question into filters. Nothing is queried here except the shop's camera and zone names."""
    org = db.session.get(Organization, org_id)
    tz = org_zone(org)
    now = (now_utc or datetime.now(timezone.utc)).replace(tzinfo=None)
    now_local = now.replace(tzinfo=timezone.utc).astimezone(tz)
    raw = (question or "").strip()
    text = " " + raw.lower() + " "
    chips: list[dict[str, Any]] = []
    filters: dict[str, Any] = {}

    # plate first (it contains digits the time parser would otherwise eat)
    found = find_plate(raw)
    if found:
        span, fixed = found
        filters["plate"] = fixed["plate"]
        label = f"Plate {fixed['display']}" + (" (look-alike characters fixed)" if fixed["repaired"] else "")
        chips.append({"kind": "plate", "label": label, "value": fixed["plate"]})
        text = re.sub(r"\s+".join(re.escape(t.lower()) for t in span), " ", text)
    else:
        sm = SUFFIX_RX.search(text)
        if sm:
            filters["plate_suffix"] = sm.group(1)
            chips.append({"kind": "plate", "label": f"Plate ending {sm.group(1)}", "value": sm.group(1)})
            text = text.replace(sm.group(0), " ")

    # what happened, before time words: "night entry" is an event, "last night" is a time
    types: list[str] = []
    kinds: set[str] = set()
    for phrase, tlist in TYPE_PHRASES:
        text, hit = _consume(text, phrase)
        if hit:
            types.extend(t for t in tlist if t not in types)
            if phrase in VEHICLE_KIND:
                kinds.add(VEHICLE_KIND[phrase])

    text, start, end, tlabels = parse_time(text, now_local)
    if start is not None:
        filters["start"] = start
        filters["end"] = end
        chips.append({"kind": "time", "label": ", ".join(tlabels) + f" ({start.strftime('%d %b %H:%M')} to "
                                                                    f"{end.strftime('%d %b %H:%M')})"})
    if "plate" in filters or "plate_suffix" in filters:
        types = types or list(VEHICLE)
        kinds = set()  # the plate is more specific than "car" or "truck"
    if types:
        filters["types"] = types
        chips.append({"kind": "type", "label": " or ".join(dict.fromkeys(label_for(t) for t in types))})
    if kinds:
        filters["vehicle_kinds"] = sorted(kinds)
        chips.append({"kind": "vehicle", "label": " or ".join(sorted(kinds))})

    for phrase, sevs in SEVERITY_PHRASES:
        text, hit = _consume(text, phrase)
        if hit:
            filters["severity"] = sevs
            chips.append({"kind": "severity", "label": " or ".join(sevs)})
            break
    for phrase, fb in FEEDBACK_PHRASES:
        text, hit = _consume(text, phrase)
        if hit:
            filters["feedback"] = fb
            chips.append({"kind": "rating", "label": {"down": "rated wrong", "up": "rated correct",
                                                      "unrated": "not rated yet"}[fb]})
            break

    # places: camera names, then zone names
    cams = Camera.query.filter_by(organization_id=org_id).all()
    zones = Zone.query.filter_by(organization_id=org_id).all()
    if camera_scope is not None:  # never match (or reveal) another branch's camera or area names
        cams = [c for c in cams if c.id in camera_scope]
        zones = [z for z in zones if z.camera_id in camera_scope]
    leftovers = _tokens(text)
    cam_hits: dict[int, int] = {}
    zone_hits: dict[str, int] = {}
    used: set[str] = set()
    for tok in leftovers:
        if len(tok) < 3:
            continue
        for c in cams:
            if any(w == tok or (len(tok) >= 4 and w.startswith(tok)) for w in _tokens(c.name.lower())):
                cam_hits[c.id] = cam_hits.get(c.id, 0) + 1
                used.add(tok)
        for z in zones:
            if any(w == tok or (len(tok) >= 4 and w.startswith(tok)) for w in _tokens(z.name.lower())):
                zone_hits[z.name] = zone_hits.get(z.name, 0) + 1
                used.add(tok)
    if cam_hits:
        top = max(cam_hits.values())
        ids = sorted(cid for cid, n in cam_hits.items() if n == top)
        filters["camera_ids"] = ids
        names = [c.name for c in cams if c.id in ids]
        chips.append({"kind": "camera", "label": "Camera " + " or ".join(names)})
        zone_hits = {}  # a camera is the place; a zone word inside it is not a second filter
    elif zone_hits:
        top = max(zone_hits.values())
        filters["zone_names"] = sorted(z for z, n in zone_hits.items() if n == top)
        chips.append({"kind": "zone", "label": "Area " + " or ".join(filters["zone_names"])})
    rest = [t for t in leftovers if t not in used]
    filters["_words"] = rest  # resolved against event text in run(); unknown ones are reported
    return {"filters": filters, "chips": chips, "tz": str(tz), "now": now}


def _event_words(e: Event) -> set[str]:
    meta = e.meta_json or {}
    parts = [str(v) for k, v in meta.items() if isinstance(v, str) and k not in ("source", "schema")]
    return set(re.split(r"[^\w]+", " ".join(parts).lower()))


def _mentions(word: str, words: set[str]) -> bool:
    return word in words or (len(word) >= 4 and any(w.startswith(word) for w in words))


def _plate_of(e: Event) -> Optional[str]:
    meta = e.meta_json or {}
    for key in ("plate_norm", "plate", "plate_text"):
        if meta.get(key):
            return plate_norm(meta[key])
    return None


def run(question: str, org_id: int, limit: int = 50, now_utc: Optional[datetime] = None,
        camera_scope: Optional[list[int]] = None) -> dict[str, Any]:
    """``camera_scope``: the cameras a branch-limited login may see (None = all)."""
    p = parse(question, org_id, now_utc, camera_scope)
    f = p["filters"]
    chips = list(p["chips"])
    q = Event.query.filter(Event.organization_id == org_id)
    if camera_scope is not None:
        q = q.filter(Event.camera_id.in_(camera_scope or [-1]))
    if f.get("types"):
        q = q.filter(Event.type.in_(f["types"]))
    if f.get("camera_ids"):
        q = q.filter(Event.camera_id.in_(f["camera_ids"]))
    if f.get("severity"):
        q = q.filter(Event.severity.in_(f["severity"]))
    if f.get("feedback"):
        q = q.filter(Event.feedback.is_(None) if f["feedback"] == "unrated" else Event.feedback == f["feedback"])
    if f.get("start") is not None:
        q = q.filter(Event.occurred_at >= f["start"].astimezone(timezone.utc)
                     .replace(tzinfo=None))
    if f.get("end") is not None:
        q = q.filter(Event.occurred_at < f["end"].astimezone(timezone.utc)
                     .replace(tzinfo=None))
    rows = q.order_by(Event.occurred_at.desc(), Event.id.desc()).limit(MAX_SCAN).all()
    scanned = len(rows)

    if f.get("zone_names"):
        want = {z.lower() for z in f["zone_names"]}
        zone_ids = {z.id for z in Zone.query.filter_by(organization_id=org_id).all() if z.name.lower() in want}
        rows = [e for e in rows if str((e.meta_json or {}).get("zone_name") or "").lower() in want
                or (e.meta_json or {}).get("zone_id") in zone_ids]
    if f.get("vehicle_kinds"):
        rows = [e for e in rows if str((e.meta_json or {}).get("label") or "").lower() in f["vehicle_kinds"]]
    if f.get("plate"):
        rows = [e for e in rows if _plate_of(e) and best_match(f["plate"], [(e.id, _plate_of(e))], max_cost=1.0)]
    if f.get("plate_suffix"):
        rows = [e for e in rows if (_plate_of(e) or "").endswith(f["plate_suffix"])]

    # Leftover words: keep the ones the shop's own event text contains (a zone name, a note); report the rest.
    not_understood: list[str] = []
    keywords: list[str] = []
    for w in f.get("_words", []):
        if len(w) >= 3 and any(_mentions(w, _event_words(e)) for e in rows):
            keywords.append(w)
        else:
            not_understood.append(w)
    for w in keywords:
        rows = [e for e in rows if _mentions(w, _event_words(e))]
    if keywords:
        chips.append({"kind": "words", "label": "Mentions " + ", ".join(f"“{w}”" for w in keywords)})

    understood = bool(chips)
    if not understood:
        rows = []
    total = len(rows)
    events = [{**e.to_dict(), "label": label_for(e.type), "plate": _plate_of(e)} for e in rows[:min(limit, MAX_RESULTS)]]
    return {
        "query": question,
        "mode": "filters" if understood else "none",
        "understood": chips,
        "not_understood": not_understood,
        "filters": _public_filters(f),
        "total": total,
        "scanned": scanned,
        "capped": scanned >= MAX_SCAN,
        "events": events,
        "note": None if understood else "I could not turn any of those words into a filter. Try a camera name, "
                                        "a time (yesterday evening), or what happened (vehicle, queue, counter empty).",
    }


def _public_filters(f: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in f.items() if not k.startswith("_") and k not in ("start", "end")}
    for k in ("start", "end"):
        if f.get(k) is not None:
            out[k] = f[k].isoformat()
    return out

