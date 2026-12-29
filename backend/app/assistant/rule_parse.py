"""Phase 7: read an owner's plain-language rule request into a structured request (no shop data needed).

The result is the same shape the local model is asked to produce (see rule_draft.MODEL_SCHEMA), so the drafter can
use either. It holds only what the words say: places stay as words, times as written. Conventions (what "night"
means, what "opening hours" are in this shop) are applied later by rule_draft.resolve, where they are shown to the
owner as assumptions.
"""

from __future__ import annotations

import re
from typing import Any, Optional

NUM_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
             "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
NUM = r"(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|forty|fifty)"
DAY_NAMES = {"monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2, "wed": 2, "thursday": 3,
             "thu": 3, "thurs": 3, "friday": 4, "fri": 4, "saturday": 5, "sat": 5, "sunday": 6, "sun": 6,
             "ஞாயிறு": 6, "சனி": 5, "रविवार": 6, "शनिवार": 5}

REQUEST_EN = re.compile(
    r"^(please |pls |kindly |can you |could you |i want you to |i want to )?("
    r"tell me|let me know|alert me|notify me|warn me|wake me|inform me|ping me|message me|email me|text me|"
    r"send (me|an alert|a message|a telegram|an email|every|all|alerts?)|"
    r"create|make|set up|setup|add|watch|monitor|turn|switch|disable|enable|delete|remove|"
    r"pause|mute|unmute|resume|stop|start|change|edit|update|i want (an )?alerts?|alert (me )?(if|when)|"
    r"give me an alert)\b")
REQUEST_TA = ("சொல்லுங்கள்", "சொல்லு", "தெரிவி", "அனுப்பு", "நிறுத்து", "நீக்கு", "இயக்கு")
# Question words: a sentence with one of these asks about the data, even if it also says "alert".
QUESTION_WORDS = re.compile(r"என்ன|எத்தனை|எப்போது|எங்கே|யார்|எது|ஏன்|क्या|कितन|कब|कहाँ|कहां|कौन|क्यों"
                            r"|\b(tell me|let me know|show me|can you tell me) (how|what|which|whether|who|where|why|"
                            r"about the last|the last)\b")
REQUEST_HI = ("बताओ", "बताइए", "बताना", "बता देना", "भेजो", "भेजें", "भेज दो", "बंद करो", "बंद कर दो", "चालू करो",
              "हटाओ", "हटा दो", "अलर्ट दो", "सूचित करो")
QUESTION_START = re.compile(r"^(how|what|which|when did|did|does|do|is|are|was|were|why|who|show|list)\b")

NEW_PEOPLE = re.compile(
    r"\b(add|include|also send|send (it|them|the alerts?|alerts?|this) (also )?to|forward (it|them|the alerts?)? ?to|"
    r"send( \w+){0,4} (alerts?|messages?|notifications?|it|them|this|these)( also)? to|"
    r"cc|copy)\b.*\b(my |our |the )?(brother|sister|wife|husband|son|daughter|father|mother|dad|mum|mom|manager|"
    r"staff|partner|friend|guard|watchman|colleague|boss|someone|person|number|phone number|contact)\b"
    r"|\b(manager|brother|sister|wife|husband|son|daughter|guard|watchman|partner)'?s? (phone|number|email|mobile)\b"
    r"|[\w.+-]+@[\w-]+\.[\w.]+|\+?\d[\d -]{8,}\d")

# Things people ask for that CamTrack cannot measure (it sees people, vehicles, zones and picture health only).
# Matched at word boundaries: stems at the start of a word, the rest as whole words. (Substring matching refused
# "intruder" for "rude", "High-voltage bay" and "storage room" for "age", "stock room" for "stock".)
NOT_MEASURABLE_STEMS = ("shoplift", "steal", "stole", "theft", "thie", "pickpocket", "robber", "recognis", "recogniz",
                        "smil", "satisf", "emotion", "inventor", "fight")
NOT_MEASURABLE_WORDS = ("rob", "sales?", "revenue", "money", "cash drawers?", "helmets?", "masks?", "uniforms?",
                        "faces?", "age", "gender", "weapons?", "guns?", "knife", "knives", "arguments?", "shouting",
                        "smoking", "drunk", "spill(s|ed)?", "temperature", "noise", "sound", "prices?", "stock",
                        "unhappy", "happy", "angry", "upset", "mood", "rude", "polite")
NOT_MEASURABLE = re.compile(r"\b(?:%s)|\b(?:%s)\b" % ("|".join(NOT_MEASURABLE_STEMS), "|".join(NOT_MEASURABLE_WORDS)))
PLACE_WORDS_OK = re.compile(r"\bstock ?rooms?\b")


def unmeasurable(text: str) -> bool:
    """True when the request asks about something a camera here cannot measure (theft, faces, sales, mood...)."""
    return bool(NOT_MEASURABLE.search(PLACE_WORDS_OK.sub(" ", text.lower())))


KIND_RULES: list[tuple[str, re.Pattern]] = [
    ("camera_dark_blocked", re.compile(r"\b(covered|cover(s|ed)? up|goes dark|gone dark|turns dark|dark|blocked|"
                                       r"blacked out|black screen)\b")),
    ("camera_blurred", re.compile(r"\b(blur|blurred|blurry|out of focus|dirty lens|foggy)\b")),
    ("camera_moved", re.compile(r"\bcamera\b.*\b(moved|turned|tilted|knocked|shifted|pointed away)\b|"
                                r"\b(moved|turned|tilted|knocked|shifted)\b.*\bcamera\b")),
    ("camera_health", re.compile(r"\b(camera (stops|stopped|problem|picture problem|fails|failure|offline)|"
                                 r"picture problem)\b")),
    ("fire_smoke_experimental", re.compile(r"\b(fire|smoke|flame|flames|burning)\b|தீ|आग|धुआं")),
    ("fall_assistive_experimental", re.compile(r"\b(falls?|fallen|falls down|slips?|collapses?)\b")),
    ("vehicle_gate_dwell", re.compile(r"\b(vehicle|car|truck|lorry|van|bike|tempo)s?\b.*\b(waits?|waiting|stays?|"
                                      r"parked|stands?|standing|stuck|sits?|sitting|idles?|idling|for more than|"
                                      r"longer than)\b|(गाड़ी|गाडी|ट्रक|वाहन|लॉरी|टेम्पो|வண்டி|வாகன|லாரி)"
                                      r".*(रुक|खड़ी|खड़ा|खड़े|நின்|நிற்)")),
    ("vehicle_gate_entry", re.compile(r"\b(vehicle|car|truck|lorry|van|bike|tempo)s?\b.*\b(arrives?|enters?|"
                                      r"comes?|at the gate|reaches)\b|(गाड़ी|गाडी|ट्रक|वाहन|लॉरी|टेम्पो|வண்டி|"
                                      r"வாகன|லாரி).*(आए|आये|आती|आता|पहुँच|पहुंच|வந்த|வரு)")),
    ("queue_walkaway", re.compile(r"\b(leaves?|left|walks? (out|away)|walk-?away)\b.*\b(queue|line)\b|"
                                  r"without being served")),
    ("queue_surge", re.compile(r"\b(queue|waiting in line|in line|line of)\b|வரிசை|कतार|लाइन में")),
    ("counter_unstaffed", re.compile(r"\b(nobody|no one|no-one|noone|empty|unstaffed|unattended|left alone|"
                                     r"without staff|no staff|not staffed)\b|யாரும் இல்ல|कोई न हो|कोई नहीं")),
    ("loitering", re.compile(r"\b(hangs? around|hanging around|loiter\w*|lingers?|lingering|stands? around|"
                                r"stays?|staying|waits? (for )?(more|longer)|waiting too long)\b")),
    ("line_cross", re.compile(r"\b(come in|came in|comes in|coming in|walk(ed)? in|entered|enter|footfall|"
                              r"visitors|customers|people)\b.*\b(within|in|per|an|each) (an |one |the )?hour\b|"
                              r"\bfootfall\b|\b(crossings?|counting line|line cross\w*)\b")),
    ("intrusion", re.compile(r"\b(someone|anyone|somebody|anybody|a person|any person|people|person|movement|"
                             r"motion|intruders?|intrusions?|trespass\w*|break-?in|enters?|goes into|go(es)? in)\b"
                             r"|யாராவது|நுழை|कोई आए|कोई घुसे|कोई अंदर|घुसपैठ")),
]
ALL_ALERTS = re.compile(r"\b(every|all|any) (high|critical|serious|important|urgent|medium|low)?( or critical)?"
                        r" ?(alerts?|events?|notifications?)\b|\banything\b")
CAMERA_WORD_ANY = re.compile(r"\b(any|every|all|each) cameras?\b")

OPENING = re.compile(r"\b(opening hours|business hours|shop hours|working hours|store hours|open hours|"
                     r"when (the shop |the store |we |it )?(is |are )?open)\b")
CLOSED = re.compile(r"\b(after closing|after close|after hours|after-hours|outside (opening|business|shop) hours|"
                    r"when (the shop |the store |we |it )?(is |are )?closed|closing time)\b")
NIGHT = re.compile(r"\b(at night|night ?time|overnight|in the night|only at night|nights)\b|இரவ|रात")
TIME = r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?"

CHANNEL_WORDS = [("telegram", re.compile(r"\btelegram\b|டெலிகிராம்|टेलीग्राम")),
                 ("email", re.compile(r"\b(e-?mail|mail me|my mail)\b|ஈமெயில்|ईमेल")),
                 ("web_push", re.compile(r"\b(browser|push notification|this computer|this laptop)\b"))]
WHATSAPP = re.compile(r"\bwhats ?app\b|வாட்ஸ்அப்|व्हाट्सएप")
QUIET = re.compile(r"\b(even (during|in|at) (quiet hours|night)|even at night|wake me( up)?|any hour|"
                   r"even if (it'?s|it is) (late|night)|ignore quiet hours|during quiet hours too)\b")
SEVERITY = [("critical", re.compile(r"\b(only critical|critical only|just critical)\b")),
            ("high", re.compile(r"\b(high or critical|high and critical|high and above|serious|important|urgent|"
                                r"high-priority|high priority)\b"))]

TURN_OFF = re.compile(r"\b(turn off|switch off|disable|pause|mute|stop|deactivate)\b|நிறுத்து|बंद")
TURN_ON = re.compile(r"\b(turn (it |this |the [\w ]+ )?(back )?on|switch (it |the [\w ]+ )?(back )?on|"
                     r"(back|turn) on|enable|resume|unmute|activate|re-?enable|start)\b|இயக்கு|चालू")
DELETE = re.compile(r"\b(delete|remove|get rid of|erase|drop)\b|நீக்கு|हटा")
CHANGE = re.compile(r"\b(make|change|set|edit|update|limit|move|restrict|reduce|only)\b.*\b(rule|alert|watch)\b")
LIMIT = re.compile(r"\b(make|change|set|edit|update|limit|move|restrict|reduce)\b")


def _num(token: str) -> int:
    token = token.lower()
    return int(token) if token.isdigit() else NUM_WORDS.get(token, 1)


def _norm(text: str) -> str:
    text = (text or "").strip()
    text = re.sub(r"[“”\"']", "'", text)
    text = re.sub(r"\s+", " ", text)
    return text


def is_rule_request(text: str) -> bool:
    """A request to watch for something or to change a rule (not a question about the data)."""
    q = _norm(text).lower()
    if not q or QUESTION_START.match(q) or QUESTION_WORDS.search(q):
        return False
    if REQUEST_EN.match(q):
        return True
    me = r"(tell|notify|alert|warn|inform|message|email|ping|text|call|buzz|send|update) me"
    if re.search(rf"\b{me}\b.*\b(if|when|whenever)\b", q) or re.search(rf"\b(if|when|whenever)\b.*\b{me}\b", q):
        return True
    # A change to an existing rule: any change verb together with rule / alert / watch.
    if (DELETE.search(q) or TURN_OFF.search(q) or TURN_ON.search(q) or LIMIT.search(q)) and \
            re.search(r"\b(rule|alert|alerts|watch)\b|அலர்ட்|अलर्ट", q):
        return True
    return any(w in q for w in REQUEST_TA + REQUEST_HI)


def _hhmm(h: int, m: int, suffix: Optional[str], evening: bool) -> str:
    suffix = (suffix or "").replace(".", "")
    if suffix == "pm" and h < 12:
        h += 12
    elif suffix == "am" and h == 12:
        h = 0
    elif not suffix and evening and h < 12:
        h += 12
    return f"{h % 24:02d}:{m:02d}"


def _times(q: str) -> dict[str, Any]:
    """start/end written in the request: 'after 10pm', 'between 9am and 1pm', 'from 9 to 6', 'before 8am'."""
    evening = bool(NIGHT.search(q) or re.search(r"\b(evening|tonight)\b|மாலை|शाम", q))
    q = q.replace("noon", "12:00pm").replace("midnight", "12:00am")
    m = re.search(rf"\b(?:between|from)\s+{TIME}\s+(?:and|to|till|until|-)\s+{TIME}", q)
    if m:
        s_suffix, e_suffix = m.group(3), m.group(6)
        start = _hhmm(int(m.group(1)), int(m.group(2) or 0), s_suffix or (None if e_suffix != "pm" else None), False)
        end = _hhmm(int(m.group(4)), int(m.group(5) or 0), e_suffix, False)
        if not e_suffix and not s_suffix and int(m.group(4)) < int(m.group(1)):
            end = _hhmm(int(m.group(4)), int(m.group(5) or 0), "pm", False)  # "from 9 to 6" = 09:00-18:00
        return {"start": start, "end": "24:00" if end == "00:00" else end}
    after = re.search(rf"\b(?:after|past|from)\s+{TIME}", q)
    before = re.search(rf"\b(?:before|until|till|up to)\s+{TIME}", q)
    # Tamil "இரவு 10 மணிக்கு மேல்", Hindi "रात 10 बजे के बाद" = after 22:00
    loc_after = re.search(r"(\d{1,2})\s*(?:மணிக்கு மேல்|மணிக்குப் பிறகு|बजे के बाद|बजे बाद)", q)
    out: dict[str, Any] = {}
    if after:
        out["start"] = _hhmm(int(after.group(1)), int(after.group(2) or 0), after.group(3), evening)
    elif loc_after:
        out["start"] = _hhmm(int(loc_after.group(1)), 0, None, evening)
    if before:
        end = _hhmm(int(before.group(1)), int(before.group(2) or 0), before.group(3), False)
        out["end"] = "24:00" if end == "00:00" else end
    return out


def _days(q: str) -> Optional[list[int]]:
    if re.search(r"\b(every day|daily|all days|each day)\b", q):
        return []
    if re.search(r"\bweekdays?\b|\bmonday to friday\b|\bmon-fri\b", q):
        return [0, 1, 2, 3, 4]
    if re.search(r"\bweekends?\b", q):
        return [5, 6]
    m = re.search(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|wed|thu|fri|sat|sun)"
                  r"\s*(?:to|-|till|until|through)\s*(monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
                  r"mon|tue|wed|thu|fri|sat|sun)\b", q)
    if m:
        a, b = DAY_NAMES[m.group(1)], DAY_NAMES[m.group(2)]
        return list(range(a, b + 1)) if a <= b else list(range(a, 7)) + list(range(0, b + 1))
    found = sorted({d for name, d in DAY_NAMES.items()
                    if re.search(rf"(?<![\w]){re.escape(name)}s?(?![\w])", q) and len(name) > 3})
    return found or None


def _duration(q: str) -> Optional[int]:
    m = re.search(rf"(?:for|more than|longer than|over|at least|exceeds?|beyond|than)?\s*\b{NUM}\s*"
                  rf"(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b", q)
    if re.search(r"\bhalf an? hour\b|आधा घंटा|आधे घंटे|அரை மணி", q):
        return 1800  # before the number pattern, which reads "an hour" as 60 minutes
    if m:
        n, unit = _num(m.group(1)), m.group(2)
        return n * (1 if unit.startswith("s") else 3600 if unit.startswith("h") else 60)
    m = re.search(r"(\d+)\s*(நிமிட|मिनट|நொடி|सेकंड|மணி நேர|घंटे)", q)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        return n * (1 if unit in ("நொடி", "सेकंड") else 3600 if unit in ("மணி நேர", "घंटे") else 60)
    return None


def _count(q: str) -> Optional[int]:
    m = re.search(rf"\b(more than|over|above|longer than|exceeds?|greater than)\s+{NUM}\b(?!\s*(seconds?|secs?|"
                  rf"minutes?|mins?|hours?|hrs?))", q)
    if m:
        return _num(m.group(2)) + 1
    m = re.search(rf"\b(at least|minimum of)\s+{NUM}\b(?!\s*(seconds?|minutes?|mins?|hours?))", q)
    if m:
        return _num(m.group(2))
    m = re.search(rf"\b{NUM}\s+or more\b", q)
    if m:
        return _num(m.group(1))
    m = re.search(r"(\d+)\s*(?:பேருக்கு மேல்|பேருக்கும் மேல்|से ज़्यादा|से ज्यादा|से अधिक)", q)
    if m:
        return int(m.group(1)) + 1
    return None


def _window(q: str) -> Optional[dict[str, int]]:
    m = re.search(rf"\b{NUM}\s+(?:times|intrusions?|alerts?|events?|people|crossings?)?\s*(?:within|in)\s+"
                  rf"(?:{NUM}\s+)?(minutes?|mins?|hours?|hour)\b", q)
    if not m:
        return None
    count = _num(m.group(1))
    span = _num(m.group(2)) if m.group(2) else 1
    minutes = span * (60 if m.group(3).startswith("h") else 1)
    return {"count": count, "minutes": minutes} if count > 1 else None


def _cooldown(q: str) -> Optional[int]:
    m = re.search(rf"\b(?:at most |no more than |not more than |only |max(?:imum)? )?once (?:an|a|per|every|each)"
                  rf"\s+(?:{NUM}\s+)?(minutes?|mins?|hours?|hour|day)\b", q)
    if not m:
        return None
    n = _num(m.group(1)) if m.group(1) else 1
    return n * {"m": 60, "h": 3600, "d": 86400}[m.group(2)[0]]


def _schedule(q: str) -> dict[str, Any]:
    days = _days(q)
    times = _times(q)
    if OPENING.search(q):
        kind = "opening"
    elif CLOSED.search(q):
        kind = "closed"
    elif times:
        kind = "custom"
    elif NIGHT.search(q):
        kind = "night"
    elif days is not None:
        kind = "custom"
    else:
        kind = "any"
    return {"kind": kind, "days": days, "start": times.get("start"), "end": times.get("end")}


def _kinds(q: str) -> list[str]:
    if ALL_ALERTS.search(q) and not any(p.search(q) for k, p in KIND_RULES[:9]):
        return ["*"]
    found: list[str] = []
    for kind, pat in KIND_RULES:
        if pat.search(q):
            if kind == "camera_moved" or kind.startswith("camera_"):
                found.append(kind)
                break
            found.append(kind)
            break  # the first (most specific) kind wins: one kind of event per drafted rule
    if found == ["camera_dark_blocked"] and re.search(r"\bnight\b", q) and not re.search(r"\bcamera|lens|cover",
                                                                                          q):
        found = []  # "at night" alone is a time, not a dark camera
    return found


def parse(text: str) -> dict[str, Any]:
    """The structured request (see rule_draft.MODEL_SCHEMA). Never raises."""
    raw = _norm(text)
    # Choices the owner picked on the draft card come back as "(camera: X)", "(rule: X)" or "(watch: kind)".
    picked_cam = re.search(r"\(camera:\s*([^)]+)\)", raw, re.I)
    picked_rule = re.search(r"\(rule:\s*([^)]+)\)", raw, re.I)
    picked_kind = re.search(r"\(watch:\s*([a-z_]+)\)", raw, re.I)
    raw = re.sub(r"\((?:camera|rule|watch):[^)]*\)", " ", raw, flags=re.I).strip()
    q = raw.lower()
    spec: dict[str, Any] = {"action": "create", "refuse": None, "kinds": [], "places": [], "target_rule": None,
                            "duration_seconds": None, "count_min": None, "times_in_window": None,
                            "schedule": {"kind": "any", "days": None, "start": None, "end": None},
                            "channels": [], "whatsapp": False, "quiet_hours": False, "cooldown_seconds": None,
                            "min_severity": None, "enabled": None, "name": None, "all_cameras": False}
    if NEW_PEOPLE.search(q):
        spec["action"], spec["refuse"] = "refuse", "new_people"
        return spec

    name = re.search(r"\b(?:call it|name it|named|called)\s+['\"]?([^'\".,]{2,60})", raw, re.I)
    spec["name"] = name.group(1).strip() if name else None
    spec["places"] = _places(q)
    if picked_cam:
        spec["places"] = [picked_cam.group(1).strip().lower()] + spec["places"]
    spec["all_cameras"] = bool(CAMERA_WORD_ANY.search(q))

    # Changes to an existing rule: "turn off the queue alert", "delete the intruder alert rule".
    target = re.search(r"\b(?:the |my |our )?([\w ]{2,40}?)\s+(rule|alert|watch|alerts)\b", q)
    if DELETE.search(q):
        spec["action"] = "delete"
    elif TURN_OFF.search(q) and not re.search(r"\b(if|when|whenever)\b", q):
        spec["action"], spec["enabled"] = "update", False
    elif TURN_ON.search(q) and not re.search(r"\b(if|when|whenever)\b", q):
        spec["action"], spec["enabled"] = "update", True
    elif CHANGE.search(q) and not re.search(r"\b(if|when|whenever)\b", q):
        spec["action"] = "update"
    if spec["action"] in ("update", "delete"):
        spec["target_rule"] = picked_rule.group(1).strip() if picked_rule else _target_words(raw)
        spec["schedule"] = _schedule(q)
        spec["cooldown_seconds"] = _cooldown(q)
        spec["count_min"] = _count(q)
        return spec

    spec["schedule"] = _schedule(q)
    window = _window(q)
    spec["times_in_window"] = window
    cooldown = _cooldown(q)
    spec["cooldown_seconds"] = cooldown
    rest = q
    for pat in (rf"\b{NUM}\s+(?:times|intrusions?|alerts?|events?|crossings?)?\s*(?:within|in)\s+(?:{NUM}\s+)?"
                rf"(?:minutes?|mins?|hours?|hour)\b",
                r"\bonce (?:an|a|per|every|each)\s+(?:\w+\s+)?(?:minutes?|mins?|hours?|hour|day)\b",
                r"\b(?:within|in|per) (?:an|one|the) hour\b",
                rf"\b(?:between|from)\s+{TIME}\s+(?:and|to|till|until|-)\s+{TIME}",
                rf"\b(?:after|before|past|until|till)\s+{TIME}"):
        rest = re.sub(pat, " ", rest)
    spec["kinds"] = _kinds(q)
    if picked_kind:
        spec["kinds"] = [picked_kind.group(1).lower()]
    spec["duration_seconds"] = _duration(rest)
    spec["count_min"] = _count(rest)
    if window and spec["kinds"] != ["line_cross"]:
        spec["count_min"] = None
    spec["channels"] = [c for c, pat in CHANNEL_WORDS if pat.search(q)]
    spec["whatsapp"] = bool(WHATSAPP.search(q))
    spec["quiet_hours"] = bool(QUIET.search(q))
    for sev, pat in SEVERITY:
        if pat.search(q):
            spec["min_severity"] = sev
            break
    is_unmeasurable = unmeasurable(q)
    if not spec["kinds"] and (is_unmeasurable or spec["action"] == "create" and not spec["places"]
                              and spec["schedule"]["kind"] == "any"):
        # Something a camera can't measure, or nothing to go on at all: say what CamTrack can watch.
        spec["action"] = "refuse"
        spec["refuse"] = "not_measurable"
    elif is_unmeasurable and spec["kinds"] in (["intrusion"], ["loitering"]):
        spec["action"], spec["refuse"], spec["kinds"] = "refuse", "not_measurable", []
    return spec


PLACE_STOP = {"night", "the night", "opening hours", "business hours", "quiet hours", "any camera", "all cameras",
              "every camera", "a camera", "the camera", "camera", "the camera picture", "the picture", "any time",
              "once an hour", "an hour", "the queue", "queue", "line", "the line", "a row", "weekdays", "weekends",
              "my email", "email", "telegram", "my phone", "the shop", "shop", "the store", "my shop", "a vehicle",
              "the morning", "the evening", "morning", "evening", "sundays", "mondays", "saturdays", "closing",
              "work", "being served", "something", "possible fire", "intrusions", "all", "least", "most"}


LOCAL_PLACES = (("गेट", "gate"), ("फाटक", "gate"), ("கேட்", "gate"), ("கவுண்டர்", "counter"),
                ("काउंटर", "counter"), ("दरवाज़", "door"), ("दरवाज", "door"), ("வாசல்", "door"),
                ("पार्किंग", "parking"), ("பார்க்கிங்", "parking"), ("गोदाम", "store room"), ("குடோன்", "store room"))


def _places(q: str) -> list[str]:
    """Place phrases as written: 'in the store room', 'at the gate', 'the billing counter has'."""
    out: list[str] = []
    q = re.sub(r"\b(?:within|in|per|for|every|each|once)\s+(?:an?|one|the|\d+)?\s*(?:hours?|minutes?|mins?|"
               r"seconds?|days?)\b", " ", q)  # time phrases are not places
    for m in re.finditer(r"\b(?:in|at|into|inside|near|around|outside|by|from|of|on|enters?|entering|watch|"
                         r"covers?|leaves?|crosses|passes)\s+(?:the |my |our |a |an )?"
                         r"([a-z][a-z ]{1,30}?)(?=\s+(?:for|after|before|between|during|at|on|when|if|even|with|"
                         r"within|more|longer|is|are|has|have|gets?|goes|and|or|than|to|without|only|every)\b|"
                         r"[,.?!]|$)", q):
        phrase = m.group(1).strip()
        if phrase and phrase not in PLACE_STOP and not re.match(r"^\d", phrase) and len(phrase) > 2:
            out.append(phrase)
    m = re.match(r"^.*?\b(?:if|when|whenever)\s+(?:the |my )?([a-z][a-z ]{2,30}?)\s+(?:has|is|gets|goes|have)\b", q)
    if m and m.group(1) not in PLACE_STOP and not re.match(r"^(someone|anyone|somebody|anybody|a |any |nobody|"
                                                           r"no one|there|it|a vehicle|more)", m.group(1)):
        out.append(m.group(1).strip())
    # Common place words written in Tamil or Hindi script, read as the English place word.
    for word, place in LOCAL_PLACES:
        if word in q and place not in out:
            out.append(place)
    # Tamil/Hindi requests name places in English (Billing Counter-ல், Back Store में), as owners type them.
    for m in re.finditer(r"([a-z][a-z ]{2,30}?)\s*(?:-?ல்|-?இல்|-?இல|\s+पर|\s+में)(?=\s|$)", q):
        out.append(m.group(1).strip())
    seen, uniq = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def _target_words(raw: str) -> Optional[str]:
    """The words naming an existing rule, e.g. 'queue alert' in 'Turn off the queue alert'."""
    q = raw.lower()
    q = re.sub(r"[-–](ஐ|ை)\b|-ஐ", " ", q)
    q = re.sub(r"^(please |pls |kindly |can you |could you )?(turn|switch) (off|on)\s+|"
               r"^(please |can you )?(delete|remove|get rid of|drop|limit|restrict|reduce|disable|enable|pause|mute|unmute|resume|stop|start|make|change|"
               r"edit|update|switch)\s+", "", q)
    q = re.sub(r"\b(back on|back|on|off|rule|please|now)\b", " ", q)
    q = re.sub(r"\b(work|only|at night|during .*|once .*|to .*|so .*)$", " ", q)
    q = re.sub(r"(ஐ|நிறுத்துங்கள்|நிறுத்து|நீக்குங்கள்|बंद करो|बंद कर दो|चालू करो|हटाओ|हटा दो)", " ", q)
    q = re.sub(r"^\s*(the|my|our)\s+", "", q.strip())
    q = re.sub(r"\s+", " ", q).strip(" .!?")
    return q or None
