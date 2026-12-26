"""Phase 7: turn an owner's request into a draft alert rule, check it against the shop, and save it only on
confirmation.

    words --(rule_parse.parse, or the local model with MODEL_SCHEMA)--> request
    request --(resolve: cameras, zones, channels, opening hours, existing rules)--> draft
    draft --(owner presses Save)--> confirm(): zone (if drawn) + rule + change history (undoable)

Nothing here writes to the database except confirm(). The draft lists what it assumed, what is missing, and what
might go wrong (a duplicate rule, the starter rule still sending the same alerts, a channel that would hold the
alerts back, quiet hours), so the owner sees the rule exactly as it will be saved.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any, Callable, Optional

from flask import current_app

from backend.app import alerts as alert_engine
from backend.app import metric_catalogue, rule_changes
from backend.app.assistant import rule_parse
from backend.app.assistant.tools import Ctx
from backend.app.extensions import db
from backend.app.models import AlertChannel, AlertRule, AuditLog, Camera, Organization, Zone

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}
ZONE_TYPES: dict[str, tuple[str, ...]] = {
    "intrusion": ("intrusion",), "after_hours": ("after_hours", "intrusion"), "loitering": ("dwell", "loiter", "count"),
    "queue_surge": ("queue",), "queue_walkaway": ("queue",), "counter_unstaffed": ("counter",), "line_cross": ("line",),
    "vehicle_gate_entry": ("gate",), "vehicle_gate_dwell": ("gate",)}
DURATION_FIELD = {"counter_unstaffed": "unstaffed_seconds", "loitering": "dwell_seconds",
                  "vehicle_gate_dwell": "dwell_seconds"}
COUNT_FIELD = {"queue_surge": "queue_length", "line_cross": "hourly_count", "intrusion": "count",
               "after_hours": "count", "queue_walkaway": "count"}
HEURISTIC = {"fire_smoke_experimental", "fall_assistive_experimental"}
NIGHT = ("22:00", "06:00")
DAY_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
CHANNEL_NAMES = {"telegram": "Telegram", "email": "Email", "web_push": "Browser"}
PLACE_STOP = {"the", "my", "our", "a", "an", "area", "side", "camera", "cam", "section", "zone", "place", "spot"}
GENERIC = {"counter", "door", "room", "store", "shop", "front", "back", "main", "side", "entrance", "exit", "line"}

LEAD = {
    "en": {"create": "Here is the rule I would set up. Nothing is saved until you press Save.",
           "update": "Here is the change I would make. Nothing changes until you press Save.",
           "delete": "I would delete this rule. Nothing is deleted until you press Delete.",
           "clarify": "I need one more thing before I can draft this rule.",
           "new_people": "I can only send alerts to the channels already set up. Add a new person in Settings → "
                         "Alerts first (you confirm it there), then ask me again.",
           "not_measurable": "CamTrack can't watch for that. It can see people and vehicles in zones you draw, "
                             "queues, counters left empty, people waiting too long, counting lines, and camera "
                             "picture problems."},
    "ta": {"create": "இந்த விதியை அமைக்கலாம். நீங்கள் சேமி அழுத்தும் வரை எதுவும் சேமிக்கப்படாது.",
           "update": "இந்த மாற்றத்தைச் செய்யலாம். நீங்கள் சேமி அழுத்தும் வரை எதுவும் மாறாது.",
           "delete": "இந்த விதியை நீக்கலாம். நீங்கள் நீக்கு அழுத்தும் வரை எதுவும் நீக்கப்படாது.",
           "clarify": "இந்த விதியை வரைவதற்கு இன்னும் ஒரு தகவல் வேண்டும்.",
           "new_people": "ஏற்கனவே அமைக்கப்பட்ட சேனல்களுக்கு மட்டுமே அலர்ட் அனுப்ப முடியும். புதிய நபரை Settings-ல் "
                         "முதலில் சேர்க்கவும்.",
           "not_measurable": "அதை CamTrack கண்காணிக்க முடியாது. மண்டலங்களில் உள்ள நபர்கள், வாகனங்கள், வரிசைகள், "
                             "காலியான கவுண்டர்கள், கேமரா படப் பிரச்சனைகளை மட்டுமே பார்க்கும்."},
    "hi": {"create": "यह नियम बनाया जा सकता है। Save दबाने तक कुछ भी सेव नहीं होगा।",
           "update": "यह बदलाव किया जा सकता है। Save दबाने तक कुछ नहीं बदलेगा।",
           "delete": "यह नियम हटाया जा सकता है। Delete दबाने तक कुछ नहीं हटेगा।",
           "clarify": "यह नियम बनाने से पहले एक और जानकारी चाहिए।",
           "new_people": "मैं सिर्फ़ पहले से सेट चैनलों पर अलर्ट भेज सकता हूँ। नए व्यक्ति को पहले Settings में जोड़ें।",
           "not_measurable": "CamTrack इसे नहीं देख सकता। यह ज़ोन में लोग और वाहन, कतार, खाली काउंटर, ज़्यादा देर "
                             "रुकने वाले लोग और कैमरा तस्वीर की दिक्कतें देखता है।"},
}

# -- local model extraction --------------------------------------------------------------------------------------
MODEL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["create", "update", "delete", "refuse"]},
        "refuse": {"type": ["string", "null"], "enum": ["new_people", "not_measurable", None]},
        "kinds": {"type": "array", "items": {"type": "string"}},
        "places": {"type": "array", "items": {"type": "string"}},
        "target_rule": {"type": ["string", "null"]},
        "duration_seconds": {"type": ["integer", "null"]},
        "count_min": {"type": ["integer", "null"]},
        "times_in_window": {"type": ["object", "null"], "properties": {"count": {"type": "integer"},
                                                                         "minutes": {"type": "integer"}}},
        "schedule": {"type": "object", "properties": {
            "kind": {"type": "string", "enum": ["any", "opening", "closed", "night", "custom"]},
            "days": {"type": ["array", "null"], "items": {"type": "integer"}},
            "start": {"type": ["string", "null"]}, "end": {"type": ["string", "null"]}}},
        "channels": {"type": "array", "items": {"type": "string", "enum": ["telegram", "email", "web_push"]}},
        "whatsapp": {"type": "boolean"},
        "quiet_hours": {"type": "boolean"},
        "cooldown_seconds": {"type": ["integer", "null"]},
        "min_severity": {"type": ["string", "null"], "enum": ["low", "medium", "high", "critical", None]},
        "enabled": {"type": ["boolean", "null"]},
        "name": {"type": ["string", "null"]},
    },
    "required": ["action", "kinds", "places", "schedule", "channels"],
}

MODEL_PROMPT = """You turn a shop owner's request into JSON for CamTrack, a CCTV alert app. Output only JSON that \
matches the schema. Do not invent values the request does not state; use null or empty lists.

Kinds of event (use these ids in "kinds"; pick the one that fits, usually exactly one):
{kinds}
Use ["*"] only for "every alert" / "all alerts".

This shop's cameras and zones (names exactly as the owner may write them): {places}
Existing rules: {rules}

Fields:
- action: create (a new alert), update (turn on/off or change an existing rule), delete, or refuse.
- refuse: "new_people" if the request adds a person, phone number or email address to alerts; "not_measurable" \
if it asks for something not in the kinds list (theft, sales, faces, weapons...).
- places: camera or zone names or the words the owner used for a place ("store room", "warehouse"); [] if none.
- target_rule: for update/delete, the existing rule's name.
- duration_seconds: a stated duration ("for 5 minutes" = 300, "more than 3 minutes" = 180).
- count_min: a stated number of people/vehicles/crossings; "more than N" = N+1, "at least N" = N.
- times_in_window: "3 intrusions within 10 minutes" = {{"count": 3, "minutes": 10}}.
- schedule.kind: "opening" (during opening hours), "closed" (after closing / when closed), "night" ("at night" \
with no times), "custom" (explicit times or days), "any". days: 0=Monday..6=Sunday, null if not stated. \
start/end: "HH:MM" 24-hour as stated ("after 10pm" = start "22:00", end null).
- channels: only channels the owner names (telegram, email, web_push for browser); [] means every channel.
- quiet_hours: true only if the owner says even during quiet hours / wake me / even at night.
- cooldown_seconds: "at most once an hour" = 3600.
- min_severity: only if the owner names it ("high or critical" = "high").
- enabled: for update, false to turn off, true to turn on.

Leave out everything the owner did not say: channels [] (not "telegram"), min_severity null, cooldown_seconds null, \
schedule {{"kind": "any"}}, duration_seconds null, count_min null. A request without a time is "any".

Examples (other shops):
"warn me when someone hangs around the side door for over 2 minutes" -> {{"action": "create", "kinds": \
["loitering"], "places": ["side door"], "duration_seconds": 120, "schedule": {{"kind": "any"}}, "channels": []}}
"switch off the parking alert" -> {{"action": "update", "kinds": [], "places": [], "target_rule": "parking alert", \
"enabled": false, "schedule": {{"kind": "any"}}, "channels": []}}
"email me if the kitchen camera is covered" -> {{"action": "create", "kinds": ["camera_dark_blocked"], \
"places": ["kitchen"], "schedule": {{"kind": "any"}}, "channels": ["email"]}}"""


class ModelUnavailable(Exception):
    pass


def _post(url: str, body: dict[str, Any], timeout: float) -> dict[str, Any]:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - configured local URL
            return json.loads(resp.read().decode())
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise ModelUnavailable(type(exc).__name__) from exc


def model_parse(text: str, shop: dict[str, Any],
                post: Optional[Callable[[str, dict[str, Any], float], dict[str, Any]]] = None) -> dict[str, Any]:
    """The structured request from the local model (Ollama, JSON schema output). Raises ModelUnavailable."""
    cfg = current_app.config
    model = cfg.get("ASSISTANT_LOCAL_MODEL")
    if not model:
        raise ModelUnavailable("no local model set")
    kinds = "\n".join(f"- {m['id']}: {m['label']} ({m['definition']})" for m in metric_catalogue.METRICS
                      if m["id"] != "test_alert")
    places = "; ".join([f"camera '{c.name}'" for c in shop["cameras"]] +
                       [f"zone '{z.name}' ({z.type}) on '{shop['cam_by_id'][z.camera_id].name}'" for z in shop["zones"]
                        if z.camera_id in shop["cam_by_id"]]) or "none"
    rules = "; ".join(f"'{r.name}'" for r in shop["rules"]) or "none"
    body = {"model": model, "stream": False, "think": bool(cfg.get("ASSISTANT_LOCAL_THINK", False)),
            "format": MODEL_SCHEMA, "options": {"temperature": 0},
            "messages": [{"role": "system", "content": MODEL_PROMPT.format(kinds=kinds, places=places, rules=rules)},
                         {"role": "user", "content": text}]}
    try:
        data = (post or current_app.extensions.get("assistant_local_post") or _post)(
            f"{cfg.get('ASSISTANT_LOCAL_URL', 'http://127.0.0.1:11434').rstrip('/')}/api/chat", body,
            float(cfg.get("ASSISTANT_LOCAL_TIMEOUT", 120)))
    except ModelUnavailable:
        raise
    except Exception as exc:  # any transport failure means "no model answer": the built-in parser takes over
        raise ModelUnavailable(type(exc).__name__) from exc
    if data.get("error"):
        raise ModelUnavailable(str(data["error"])[:120])
    content = re.sub(r"<think>.*?</think>", "", str((data.get("message") or {}).get("content") or ""), flags=re.S)
    try:
        raw = json.loads(content)
    except ValueError as exc:
        raise ModelUnavailable("model did not return JSON") from exc
    return _clean_spec(raw)


def _clean_spec(raw: Any) -> dict[str, Any]:
    """Coerce a model's JSON into the parser's shape; anything malformed becomes 'not stated'."""
    base = rule_parse.parse("")  # all defaults
    base.update({"action": "create", "refuse": None, "kinds": []})
    if not isinstance(raw, dict):
        return base

    def num(v: Any) -> Optional[int]:
        return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None

    action = raw.get("action")
    base["action"] = action if action in ("create", "update", "delete", "refuse") else "create"
    base["refuse"] = raw.get("refuse") if raw.get("refuse") in ("new_people", "not_measurable") else None
    valid = {m["id"] for m in metric_catalogue.METRICS} | {"*"}
    base["kinds"] = [k for k in (raw.get("kinds") or []) if isinstance(k, str) and k in valid][:1]
    base["places"] = [str(p).lower().strip() for p in (raw.get("places") or []) if isinstance(p, str) and p.strip()]
    base["target_rule"] = str(raw["target_rule"]).strip() if isinstance(raw.get("target_rule"), str) else None
    base["duration_seconds"] = num(raw.get("duration_seconds"))
    base["count_min"] = num(raw.get("count_min"))
    tw = raw.get("times_in_window")
    base["times_in_window"] = ({"count": num(tw.get("count")), "minutes": num(tw.get("minutes"))}
                               if isinstance(tw, dict) and num(tw.get("count")) and num(tw.get("minutes"))
                               and num(tw.get("count")) > 1 else None)
    sch = raw.get("schedule") if isinstance(raw.get("schedule"), dict) else {}
    hhmm = re.compile(r"^([01]?\d|2[0-4]):[0-5]\d$")
    base["schedule"] = {
        "kind": sch.get("kind") if sch.get("kind") in ("any", "opening", "closed", "night", "custom") else "any",
        "days": [d for d in sch["days"] if isinstance(d, int) and 0 <= d <= 6] if isinstance(sch.get("days"), list)
        and sch.get("days") else None,
        "start": sch.get("start") if isinstance(sch.get("start"), str) and hhmm.match(sch["start"]) else None,
        "end": sch.get("end") if isinstance(sch.get("end"), str) and hhmm.match(sch["end"]) else None}
    base["channels"] = [c for c in (raw.get("channels") or []) if c in ("telegram", "email", "web_push")]
    base["whatsapp"] = raw.get("whatsapp") is True
    base["quiet_hours"] = raw.get("quiet_hours") is True
    base["cooldown_seconds"] = num(raw.get("cooldown_seconds"))
    base["min_severity"] = raw.get("min_severity") if raw.get("min_severity") in SEVERITY_RANK else None
    base["enabled"] = raw.get("enabled") if isinstance(raw.get("enabled"), bool) else None
    base["name"] = str(raw["name"])[:120] if isinstance(raw.get("name"), str) and raw["name"].strip() else None
    if base["action"] == "refuse" and not base["refuse"]:
        base["refuse"] = "not_measurable"
    if base["action"] == "create" and not base["kinds"] and not base["refuse"]:
        base["action"], base["refuse"] = "refuse", "not_measurable"
    return base


# -- shop data ---------------------------------------------------------------------------------------------------
def shop_data(org_id: int) -> dict[str, Any]:
    cams = Camera.query.filter_by(organization_id=org_id).order_by(Camera.id).all()
    zones = Zone.query.filter_by(organization_id=org_id).order_by(Zone.id).all()
    channels = AlertChannel.query.filter_by(organization_id=org_id).order_by(AlertChannel.id).all()
    alert_engine.ensure_default_rule(org_id)
    rules = AlertRule.query.filter_by(organization_id=org_id).order_by(AlertRule.id).all()
    usable = {c.id for c in alert_engine._usable_channels(org_id)}
    return {"org": db.session.get(Organization, org_id), "cameras": cams, "zones": zones, "channels": channels,
            "usable": usable, "rules": rules, "cam_by_id": {c.id: c for c in cams}}


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if t not in PLACE_STOP}


def match_place(phrase: str, shop: dict[str, Any]) -> tuple[Optional[Camera], Optional[Zone]]:
    """Best camera (and zone) for a place phrase. Full-name matches beat partial ones; a zone gives its camera."""
    pt = _tokens(phrase)
    if not pt:
        return None, None
    best: tuple[int, int, Optional[Camera], Optional[Zone]] = (0, 0, None, None)
    for z in shop["zones"]:
        zt = _tokens(z.name)
        cam = shop["cam_by_id"].get(z.camera_id)
        if zt and cam and (zt <= pt or pt <= zt):
            score = (2, len(zt & pt))
            if score > best[:2]:
                best = (*score, cam, z)
    for c in shop["cameras"]:
        ct = _tokens(c.name)
        if not ct:
            continue
        if ct <= pt or pt <= ct:
            score = (2, len(ct & pt) + 0.5)
        elif (ct & pt) - GENERIC:
            score = (1, len(ct & pt))
        else:
            continue
        if score > best[:2]:
            best = (*score, c, None)
    if best[0] == 0:
        for z in shop["zones"]:
            if (_tokens(z.name) & pt) - GENERIC and shop["cam_by_id"].get(z.camera_id):
                return shop["cam_by_id"][z.camera_id], z
    return best[2], best[3]


def _hm(value: str) -> int:
    h, m = value.split(":")
    return int(h) * 60 + int(m)


def _fmt_schedule(s: dict[str, Any], short: bool = False) -> str:
    if not s:
        return "any time"
    days = s.get("days") or []
    dtext = "every day" if not days or len(days) == 7 else (
        f"{DAY_SHORT[days[0]]}–{DAY_SHORT[days[-1]]}" if days == list(range(days[0], days[-1] + 1)) and len(days) > 2
        else ", ".join(DAY_SHORT[d] for d in days))
    if s.get("start") == "00:00" and s.get("end") == "24:00":
        return dtext
    if short:
        return f"{s['start']}–{s['end']}" if dtext == "every day" else f"{dtext} {s['start']}–{s['end']}"
    return f"{dtext}, {s['start']}–{s['end']}" + (" (runs past midnight)" if _hm(s["end"]) < _hm(s["start"]) else "")


def _opening(org: Optional[Organization]) -> dict[str, Any]:
    oh = dict((org.opening_hours if org else None) or {})
    return oh if oh.get("start") and oh.get("end") else {}


def _schedule(spec_sched: dict[str, Any], org: Optional[Organization], notes: list[str]
              ) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    """(schedule, missing). Applies the conventions in rule_requests_v1.json and records each as an assumption."""
    kind = spec_sched.get("kind") or "any"
    days = spec_sched.get("days")
    start, end = spec_sched.get("start"), spec_sched.get("end")
    oh = _opening(org)
    if kind in ("opening", "closed") and not oh:
        return None, "opening_hours"
    if kind == "opening":
        odays = oh.get("days") or list(range(7))
        use = sorted(set(odays) & set(days)) if days else sorted(odays)
        notes.append(f"Opening hours: {_fmt_schedule({'days': use, 'start': oh['start'], 'end': oh['end']})} "
                     "(from Settings).")
        return {"days": [] if len(use) == 7 else use, "start": oh["start"], "end": oh["end"]}, None
    if kind == "closed":
        notes.append(f"After closing = {oh['end']} to {oh['start']} (your opening hours).")
        odays = oh.get("days") or list(range(7))
        if len(odays) < 7:
            shut = ", ".join(DAY_SHORT[d] for d in range(7) if d not in odays)
            notes.append(f"On days the shop is shut all day ({shut}) only {oh['end']}–{oh['start']} is covered; "
                         "add a second rule for those days if you need them.")
        return {"days": days or [], "start": oh["end"], "end": oh["start"]}, None
    if kind == "night" and not start and not end:
        notes.append(f"“At night” = {NIGHT[0]}–{NIGHT[1]}. Change the times if your nights are different.")
        return {"days": days or [], "start": NIGHT[0], "end": NIGHT[1]}, None
    if start or end:
        if start and not end:
            if oh:
                end = oh["start"]
                notes.append(f"Runs from {start} until opening time ({end}).")
            elif _hm(start) >= 12 * 60:
                end = NIGHT[1]
                notes.append(f"Runs from {start} until {end} next morning.")
            else:
                end = "24:00"
        if end and not start:
            start = "00:00"
        if start == end:
            return None, "times"
        return {"days": days or [], "start": start, "end": end}, None
    if days:
        return {"days": days, "start": "00:00", "end": "24:00"}, None
    return {}, None


def _label(kind: str) -> str:
    return "every kind of alert" if kind == "*" else metric_catalogue.label(kind).lower()


def _default_severity(kinds: list[str]) -> int:
    if "*" in kinds:
        return 1
    return min((SEVERITY_RANK.get((metric_catalogue.metric(k) or {}).get("default_severity", "medium"), 2)
                for k in kinds), default=2)


def _find_rule(words: Optional[str], kinds: list[str], shop: dict[str, Any]) -> tuple[Optional[AlertRule], list]:
    rules = shop["rules"]
    wt = _tokens(words or "") - {"rule", "please"}
    if wt:
        scored = []
        for r in rules:
            rt = _tokens(r.name) - {"rule"}
            if rt and (rt <= wt or wt <= rt):
                scored.append((2, len(rt & wt), r))
            elif (rt & wt) - {"alert", "alerts", "watch"}:
                scored.append((1, len(rt & wt), r))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        if scored and (len(scored) == 1 or scored[0][:2] > scored[1][:2]):
            return scored[0][2], []
        if scored:
            return None, [s[2] for s in scored]
    if kinds and kinds != ["*"]:
        hits = [r for r in rules if set(kinds) & set(r.event_types or [])]
        if len(hits) == 1:
            return hits[0], []
        return None, hits
    return None, list(rules)


# -- resolve -----------------------------------------------------------------------------------------------------
def resolve(ctx: Ctx, spec: dict[str, Any], lang: str = "en", source: str = "built-in") -> dict[str, Any]:
    shop = shop_data(ctx.org_id)
    org = shop["org"]
    notes: list[str] = []
    out: dict[str, Any] = {"action": spec["action"], "source": source, "lang": lang, "assumptions": notes,
                           "warnings": [], "summary": [], "rule": None, "target": None, "changes": None,
                           "zone_needed": None, "missing": None, "choices": [], "reason": None, "spec": spec}

    def clarify(missing: str, text: str, choices: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
        out.update(action="clarify", missing=missing, choices=choices or [])
        out["summary"] = [text]
        out["lead"] = LEAD[lang]["clarify"]
        return out

    if spec["action"] == "refuse":
        out.update(reason=spec.get("refuse") or "not_measurable")
        out["lead"] = LEAD[lang][out["reason"]]
        return out

    if spec["action"] in ("update", "delete"):
        rule, options = _find_rule(spec.get("target_rule"), spec.get("kinds") or [], shop)
        if rule is None:
            return clarify("rule", "Which rule do you mean?",
                           [{"id": r.id, "name": r.name} for r in (options or shop["rules"])][:8])
        out["target"] = {"id": rule.id, "name": rule.name, "is_default": rule.is_default}
        if spec["action"] == "delete":
            out["summary"] = [f"Delete the rule “{rule.name}”.",
                              "You can undo this afterwards from the Rules page."]
            if rule.is_default:
                out["warnings"].append({"code": "starter_rule", "text": "This is the starter rule that sends every "
                                        "alert at medium or above. Without it, only your own rules send alerts."})
            out["lead"] = LEAD[lang]["delete"]
            return out
        changes: dict[str, Any] = {}
        if spec.get("enabled") is not None:
            changes["enabled"] = bool(spec["enabled"])
        sched_spec = spec.get("schedule") or {}
        if (sched_spec.get("kind") or "any") != "any":
            sched, missing = _schedule(sched_spec, org, notes)
            if missing == "opening_hours":
                return clarify("opening_hours", "What are your opening hours? Set them once in Settings and I'll "
                                                "use them for rules.")
            if sched is not None:
                changes["schedule"] = sched
        if spec.get("cooldown_seconds"):
            changes["cooldown_seconds"] = int(spec["cooldown_seconds"])
        if spec.get("count_min") and rule.field:
            changes["field_min"] = float(spec["count_min"])
        if not changes:
            return clarify("change", f"What should change in “{rule.name}”? For example: turn it off, only at "
                                     "night, or at most once an hour.")
        out["changes"] = changes
        lines = [f"Rule: “{rule.name}”."]
        if "enabled" in changes:
            lines.append("Turn it on." if changes["enabled"] else
                         "Turn it off (it stays in your list and can be turned back on).")
        if "schedule" in changes:
            lines.append(f"When: {_fmt_schedule(changes['schedule'])} (was {_fmt_schedule(rule.schedule_json or {})}).")
        if "cooldown_seconds" in changes:
            lines.append(f"At most one alert every {changes['cooldown_seconds'] // 60} min per camera.")
        if "field_min" in changes:
            lines.append(f"Threshold: {rule.field} {int(changes['field_min'])} or more.")
        out["summary"] = lines
        out["lead"] = LEAD[lang]["update"]
        return out

    # create
    kinds = list(spec.get("kinds") or [])
    if not kinds:  # a time or place, but not what to watch for: ask, with the common choices
        return clarify("kind", "What should I watch for?",
                       [{"id": k, "name": _label(k)} for k in ASK_KINDS])
    kind = kinds[0]
    cams: list[Camera] = []
    zone_hits: list[Zone] = []
    unknown: list[str] = []
    for phrase in spec.get("places") or []:
        cam, zone = match_place(phrase, shop)
        if cam is None:
            unknown.append(phrase)
            continue
        if cam not in cams:
            cams.append(cam)
        if zone is not None and zone.type in ZONE_TYPES.get(kind, ()):
            zone_hits.append(zone)
    if unknown and not cams and len(shop["cameras"]) == 1:
        cams = [shop["cameras"][0]]
        notes.append(f"Using {cams[0].name}, your only camera, for “{unknown[0]}”.")
    elif unknown and not cams:
        return clarify("camera", f"I couldn't find a camera for “{unknown[0]}”. Which camera shows it?",
                       [{"id": c.id, "name": c.name} for c in shop["cameras"]])
    elif unknown:
        notes.append(f"No camera matched “{', '.join(unknown)}”; using {', '.join(c.name for c in cams)}.")

    zone_ids: list[int] = sorted({z.id for z in zone_hits})
    zone_needed = None
    needs = ZONE_TYPES.get(kind)
    if needs:
        scope = cams or shop["cameras"]
        have = [z for z in shop["zones"] if z.type in needs and z.camera_id in {c.id for c in scope}]
        if cams and unknown and not zone_hits:
            # A place the shop has no zone for yet ("the godown"): draw a new zone named after it.
            c = cams[0]
            zone_needed = {"camera_id": c.id, "camera": c.name, "type": needs[0],
                           "name": unknown[0].strip()[:1].upper() + unknown[0].strip()[1:60]}
        elif cams:
            missing_on = [c for c in cams if not any(z.camera_id == c.id for z in have)]
            if missing_on:
                c = missing_on[0]
                zone_needed = {"camera_id": c.id, "camera": c.name, "type": needs[0],
                               "name": {"intrusion": "Watched area", "dwell": "Waiting area", "queue": "Queue",
                                        "counter": "Counter", "line": "Counting line", "gate": "Gate"}.get(
                                   needs[0], "Zone")}
        elif not have:
            return clarify("camera", f"To watch for {_label(kind)} I need an area drawn on a camera. Which camera "
                                     "should I use?", [{"id": c.id, "name": c.name} for c in shop["cameras"]])
        if not zone_ids and not zone_needed and cams:
            notes.append(f"Covers the {', '.join(sorted({z.name for z in have}))} zone(s) already drawn on "
                         f"{', '.join(c.name for c in cams)}.")

    sched, missing = _schedule(spec.get("schedule") or {}, org, notes)
    if missing == "opening_hours":
        return clarify("opening_hours", "What are your opening hours? Set them once in Settings → Shop and I'll "
                                        "use them for this rule and later ones.")
    if missing == "times":
        return clarify("times", "The start and end times are the same. When should this rule run?")

    field, field_min = None, None
    if spec.get("duration_seconds") and kind in DURATION_FIELD:
        field, field_min = DURATION_FIELD[kind], float(spec["duration_seconds"])
    elif spec.get("count_min") and kind in COUNT_FIELD:
        field, field_min = COUNT_FIELD[kind], float(spec["count_min"])
    elif spec.get("duration_seconds"):
        notes.append(f"{_label(kind).capitalize()} alerts don't measure time, so the duration was not used.")
    min_count, window = 1, 10
    tw = spec.get("times_in_window")
    if tw:
        min_count, window = int(tw["count"]), int(tw["minutes"])

    by_type: dict[str, list[AlertChannel]] = {}
    for ch in shop["channels"]:
        by_type.setdefault(ch.type, []).append(ch)
    channel_ids: list[int] = []
    for ctype in spec.get("channels") or []:
        if ctype not in by_type:
            return clarify("channel", f"{CHANNEL_NAMES[ctype]} is not set up yet. Set it up in Settings → Alerts, "
                                      "or I can send to the channels you already have.")
        channel_ids += [c.id for c in by_type[ctype]]
    if spec.get("whatsapp"):
        out["warnings"].append({"code": "whatsapp", "text": "WhatsApp is not available yet (it needs a verified "
                                "Meta Business account). This rule uses your other channels."})

    severity = spec.get("min_severity") or "low"
    rule = {"name": "", "enabled": True, "event_types": kinds, "camera_ids": sorted(c.id for c in cams),
            "zone_ids": zone_ids, "min_severity": severity, "schedule": sched or {}, "min_count": min_count,
            "window_minutes": window, "field": field, "field_min": field_min,
            "cooldown_seconds": int(spec["cooldown_seconds"]) if spec.get("cooldown_seconds") else 300,
            "channel_ids": sorted(set(channel_ids)), "send_in_quiet_hours": bool(spec.get("quiet_hours"))}
    rule["name"] = (spec.get("name") or _auto_name(rule, cams, shop))[:120]
    out["rule"] = rule
    out["zone_needed"] = zone_needed
    out["warnings"] += check(rule, shop, zone_needed)
    out["summary"] = describe(rule, shop, zone_needed)
    out["lead"] = LEAD[lang]["create"]
    return out


def _auto_name(rule: dict[str, Any], cams: list[Camera], shop: dict[str, Any]) -> str:
    kind = rule["event_types"][0]
    where = ", ".join(c.name for c in cams) if cams else "Any camera"
    what = {"counter_unstaffed": "counter empty", "intrusion": "someone in the area", "loitering": "waiting too long",
            "queue_surge": "long queue", "line_cross": "footfall", "vehicle_gate_dwell": "vehicle waiting",
            "*": "all alerts"}.get(kind, _label(kind))
    extra = ""
    if rule["field"] and rule["field"].endswith("seconds"):
        extra = f" {int(rule['field_min'] // 60) or int(rule['field_min'])}{' min' if rule['field_min'] >= 60 else ' s'}"
    elif rule["field"]:
        extra = f" {int(rule['field_min'])}+"
    when = "" if not rule["schedule"] else f", {_fmt_schedule(rule['schedule'], short=True)}"
    return f"{where}: {what}{extra}{when}"


def describe(rule: dict[str, Any], shop: dict[str, Any], zone_needed: Optional[dict[str, Any]] = None) -> list[str]:
    cams = shop["cam_by_id"]
    zones = {z.id: z for z in shop["zones"]}
    kinds = rule["event_types"]
    lines = [f"Watch for: {_label(kinds[0]) if len(kinds) == 1 else ', '.join(_label(k) for k in kinds)}."]
    where = ", ".join(cams[i].name for i in rule["camera_ids"] if i in cams) or "every camera"
    if rule["zone_ids"]:
        where += " (zone " + ", ".join(zones[i].name for i in rule["zone_ids"] if i in zones) + ")"
    if zone_needed:
        where += f" — you need to draw the {zone_needed['type']} area on {zone_needed['camera']} first"
    lines.append(f"Where: {where}.")
    if rule["field"]:
        value = rule["field_min"]
        if rule["field"].endswith("seconds"):
            text = (f"{int(value // 60)} minutes or more" if value >= 60 and value % 60 == 0
                    else f"{int(value)} seconds or more")
        else:
            text = f"{int(value)} or more"
        label = {"unstaffed_seconds": "Counter empty for", "dwell_seconds": "Staying for",
                 "queue_length": "People in the queue:", "hourly_count": "Crossings in the hour:",
                 "count": "People in the zone:"}.get(rule["field"], rule["field"])
        lines.append(f"When: {label} {text}.")
    if rule["min_count"] > 1:
        lines.append(f"Only when it happens {rule['min_count']} times within {rule['window_minutes']} minutes.")
    lines.append(f"Active: {_fmt_schedule(rule['schedule'])}.")
    if rule["min_severity"] != "low":
        lines.append(f"Only alerts at {rule['min_severity']} or above.")
    chans = {c.id: c for c in shop["channels"]}
    to = ", ".join(CHANNEL_NAMES.get(chans[i].type, chans[i].type) for i in rule["channel_ids"] if i in chans)
    lines.append(f"Send to: {to or 'every channel you have set up'}.")
    lines.append(f"Then quiet for {rule['cooldown_seconds'] // 60} min per camera (no repeat alerts).")
    if rule["send_in_quiet_hours"]:
        lines.append("Also sends during your quiet hours.")
    return lines


def _covers(other: AlertRule, rule: dict[str, Any]) -> bool:
    """Would `other` also send the events this rule asks for?"""
    if not other.enabled:
        return False
    types = other.event_types or []
    if "*" not in types and not set(rule["event_types"]) <= set(types):
        return False
    if other.camera_ids and (not rule["camera_ids"] or not set(rule["camera_ids"]) <= set(other.camera_ids)):
        return False
    if other.zone_ids and (not rule["zone_ids"] or not set(rule["zone_ids"]) <= set(other.zone_ids)):
        return False
    return SEVERITY_RANK.get(other.min_severity, 2) <= _default_severity(rule["event_types"]) and not other.field


def check(rule: dict[str, Any], shop: dict[str, Any], zone_needed: Optional[dict[str, Any]] = None
          ) -> list[dict[str, Any]]:
    """Problems the owner should see before saving: duplicates, overlaps, channels or quiet hours that would hold
    the alerts back, experimental detections."""
    out: list[dict[str, Any]] = []
    org = shop["org"]
    key = lambda r: (sorted(r["event_types"]), r["camera_ids"], r["zone_ids"], r["schedule"] or {}, r["field"],  # noqa: E731
                     r["field_min"], r["min_count"], r["channel_ids"])
    for other in shop["rules"]:
        od = other.to_dict()
        if key(od) == key(rule):
            out.append({"code": "duplicate", "rule_id": other.id,
                        "text": f"“{other.name}” already does exactly this{'' if other.enabled else ' (it is off)'}."})
    narrower = bool(rule["schedule"] or rule["field"] or rule["min_count"] > 1 or rule["camera_ids"]
                    or rule["zone_ids"] or rule["channel_ids"])
    for other in shop["rules"]:
        if any(w.get("rule_id") == other.id for w in out) or not _covers(other, rule):
            continue
        if other.is_default and narrower:
            out.append({"code": "starter_overlap", "rule_id": other.id, "fix": {"disable_rule_id": other.id},
                        "text": f"Your starter rule “{other.name}” already sends every {_label(rule['event_types'][0])}"
                                f" alert at {other.min_severity} or above, at any time. You'd still get those "
                                "outside this rule's limits. Turn the starter rule off when saving?"})
        elif not other.is_default:
            out.append({"code": "overlap", "rule_id": other.id,
                        "text": f"“{other.name}” already sends these alerts too. Each alert is sent once per channel, "
                                "by your own rule first."})
    sev = _default_severity(rule["event_types"])
    targets = [c for c in shop["channels"] if c.id in shop["usable"]
               and (not rule["channel_ids"] or c.id in rule["channel_ids"])]
    if not targets:
        out.append({"code": "no_channel", "text": "No alert channel is ready, so nobody would be told. Set up "
                                                  "Telegram, email or this browser in Settings → Alerts."})
    for c in targets:
        if SEVERITY_RANK.get(c.min_severity, 2) > sev and "*" not in rule["event_types"]:
            out.append({"code": "channel_minimum", "channel_id": c.id,
                        "text": f"{CHANNEL_NAMES.get(c.type, c.type)} only sends {c.min_severity} and above; these "
                                "alerts are lower, so it would hold them back. Lower its minimum in Settings."})
    if org and org.quiet_hours_start is not None and org.quiet_hours_end is not None \
            and not rule["send_in_quiet_hours"] and not (org.quiet_hours_allow_high and sev >= 3):
        qs, qe = int(org.quiet_hours_start), int(org.quiet_hours_end)
        if qs != qe and _overlaps_quiet(rule["schedule"], qs, qe):
            out.append({"code": "quiet_hours", "fix": {"send_in_quiet_hours": True},
                        "text": f"This rule runs during your quiet hours ({qs:02d}:00–{qe:02d}:00), when its alerts "
                                "would be held back. Tick “also send during quiet hours” if you want them then."})
    for k in rule["event_types"]:
        if k in HEURISTIC:
            out.append({"code": "experimental", "text": f"{metric_catalogue.label(k)} is a rough heuristic, not a "
                        "certified detector. Expect false alarms and misses; never rely on it for safety."})
    if rule["field"] == "unstaffed_seconds" and rule["field_min"] < 60:
        out.append({"code": "edge_threshold", "text": "The shop PC reports an empty counter after 60 seconds by "
                                                      "default, so shorter limits act as 60 seconds."})
    if zone_needed:
        out.append({"code": "zone_needed", "text": f"{zone_needed['camera']} has no {zone_needed['type']} area yet. "
                                                   "Draw it on the camera picture below before saving."})
    return out


def _overlaps_quiet(schedule: dict[str, Any], qs: int, qe: int) -> bool:
    quiet = {h for h in range(24) if (qs <= h < qe if qs < qe else (h >= qs or h < qe))}
    if not schedule:
        return bool(quiet)
    s, e = _hm(schedule["start"]) // 60, max(_hm(schedule["end"]) - 1, 0) // 60
    hours = set(range(s, e + 1)) if _hm(schedule["end"]) > _hm(schedule["start"]) else (
        set(range(s, 24)) | set(range(0, e + 1)))
    return bool(hours & quiet)


# -- the whole step ----------------------------------------------------------------------------------------------
def draft(ctx: Ctx, text: str, lang: str = "en", mode: str = "offline") -> dict[str, Any]:
    """mode: offline (built-in parser), local (model, built-in if it fails), hybrid (built-in, model when the
    built-in parser could not understand the request)."""
    spec, source = None, "built-in"
    built = rule_parse.parse(text)
    if mode == "local":
        try:
            spec, source = model_parse(text, shop_data(ctx.org_id)), "local model"
            if built.get("refuse") == "new_people":  # never let a model add people
                spec = built
        except ModelUnavailable:
            spec = None
    if spec is None:
        spec = built
    result = resolve(ctx, spec, lang, "built-in" if spec is built else source)
    # Hybrid asks the model only when the built-in parser found nothing to watch and nothing it knows is
    # unmeasurable. A built-in question ("which camera?", "set opening hours") or refusal is never overridden:
    # measured, letting the model replace those turned correct questions into wrong rules.
    no_target = (result["action"] == "clarify" and result.get("missing") == "kind") or (
        result.get("reason") == "not_measurable" and not rule_parse.unmeasurable(text))
    if mode == "hybrid" and no_target and built.get("refuse") != "new_people":
        try:
            mspec = model_parse(text, shop_data(ctx.org_id))
            alt = resolve(ctx, mspec, lang, "local model")
            if alt["action"] in ("create", "update", "delete") or (
                    result["action"] == "refuse" and alt["action"] == "clarify"):
                result = alt
        except ModelUnavailable:
            pass
    return result


def confirm(ctx: Ctx, user_id: Optional[int], payload: dict[str, Any]) -> tuple[Optional[dict[str, Any]],
                                                                                  Optional[str]]:
    """Save a draft the owner confirmed. payload: action, rule (create) | target_id + changes (update) | target_id
    (delete), zone (optional: name, type, camera_id, polygon), disable_rule_ids, request_text."""
    org_id = ctx.org_id
    action = payload.get("action")
    text = str(payload.get("request_text") or "")[:500]
    changes_made: list[int] = []
    if action == "create":
        data = dict(payload.get("rule") or {})
        zone = payload.get("zone")
        if zone:
            cam = Camera.query.filter_by(id=zone.get("camera_id"), organization_id=org_id).first()
            poly = zone.get("polygon") or []
            ztype = str(zone.get("type") or "intrusion")
            if cam is None:
                return None, "The camera for the new zone is not in this shop."
            if ztype not in ("intrusion", "line", "count", "queue", "counter", "service", "exit", "dwell", "gate"):
                return None, "That kind of zone can't be drawn here."
            if (not isinstance(poly, list) or len(poly) < (2 if ztype == "line" else 3)
                    or any(not isinstance(p, dict) or any(type(p.get(k)) not in (int, float) or not 0 <= p[k] <= 1
                                                          for k in ("x", "y")) for p in poly)):
                return None, "Draw the zone with at least three points on the picture."
            z = Zone(organization_id=org_id, camera_id=cam.id, name=str(zone.get("name") or "Zone")[:100], type=ztype,
                     polygon_json=poly, schedule_json={})
            db.session.add(z)
            db.session.flush()
            data["zone_ids"] = sorted(set(list(data.get("zone_ids") or []) + [z.id]))
            data["camera_ids"] = sorted(set(list(data.get("camera_ids") or []) + [cam.id]))
            db.session.add(AuditLog(organization_id=org_id, user_id=user_id, action="CREATE_ZONE",
                                    detail=f"Created {ztype} zone '{z.name}' on camera #{cam.id} (assistant draft)"))
        if AlertRule.query.filter_by(organization_id=org_id).count() >= 100:
            return None, "A shop can have up to 100 rules."
        fields, err = alert_engine.validate_rule(data, org_id)
        if err:
            return None, err
        rule = AlertRule(organization_id=org_id, **fields)
        db.session.add(rule)
        db.session.flush()
        changes_made.append(rule_changes.record(org_id, user_id, "create", rule, None, "assistant", text).id)
    elif action in ("update", "delete"):
        rule = AlertRule.query.filter_by(id=payload.get("target_id"), organization_id=org_id).first()
        if rule is None:
            return None, "That rule no longer exists."
        before = rule_changes.snapshot(rule)
        if action == "delete":
            changes_made.append(rule_changes.record(org_id, user_id, "delete", rule, before, "assistant", text).id)
            db.session.delete(rule)
        else:
            merged = {**rule.to_dict(), **{k: v for k, v in (payload.get("changes") or {}).items()
                                           if k in rule_changes.SNAPSHOT_KEYS and k != "is_default"}}
            fields, err = alert_engine.validate_rule(merged, org_id)
            if err:
                return None, err
            for key, value in fields.items():
                setattr(rule, key, value)
            db.session.flush()
            changes_made.append(rule_changes.record(org_id, user_id, "update", rule, before, "assistant", text).id)
    else:
        return None, "Nothing to save."
    for rid in payload.get("disable_rule_ids") or []:
        other = AlertRule.query.filter_by(id=rid, organization_id=org_id).first()
        if other is not None and other.enabled and (action != "delete" or other.id != payload.get("target_id")):
            before = rule_changes.snapshot(other)
            other.enabled = False
            db.session.flush()
            changes_made.append(rule_changes.record(org_id, user_id, "update", other, before, "assistant", text).id)
    db.session.add(AuditLog(organization_id=org_id, user_id=user_id, action="ASSISTANT_RULE_CONFIRMED",
                            detail=f"{action} via assistant: changes {changes_made}"[:255]))
    db.session.commit()
    saved = AlertRule.query.filter_by(id=rule.id).first() if action != "delete" else None
    return {"action": action, "rule": saved.to_dict() if saved else None, "change_ids": changes_made}, None


ASK_KINDS = ("intrusion", "loitering", "counter_unstaffed", "queue_surge", "vehicle_gate_entry", "camera_dark_blocked")

GROUPS = [("Security", {"intrusion", "after_hours", "loitering"}),
          ("Service", {"queue_surge", "queue_walkaway", "counter_unstaffed", "line_cross", "ops_watch_alert"}),
          ("Vehicles", {"vehicle_gate_entry", "vehicle_gate_dwell"}),
          ("Camera health", {"camera_health", "camera_dark_blocked", "camera_blurred", "camera_moved"}),
          ("Safety (experimental)", HEURISTIC)]


def organize(org_id: int) -> dict[str, Any]:
    """The shop's rules in groups, with each rule's problems (checked against the other rules)."""
    shop = shop_data(org_id)
    groups: dict[str, list[int]] = {}
    issues: dict[int, list[dict[str, Any]]] = {}
    for rule in shop["rules"]:
        kinds = set(rule.event_types or [])
        name = "Everything" if "*" in kinds else next((g for g, ks in GROUPS if kinds & ks), "Other")
        groups.setdefault(name, []).append(rule.id)
        if not rule.enabled:
            continue
        others = {**shop, "rules": [r for r in shop["rules"] if r.id != rule.id]}
        d = rule.to_dict()
        found = [w for w in check(d, others) if w["code"] != "zone_needed"]
        if rule.is_default:
            found = [w for w in found if w["code"] not in ("overlap", "starter_overlap")]
        if found:
            issues[rule.id] = found
    order = ["Everything", "Security", "Service", "Vehicles", "Camera health", "Safety (experimental)", "Other"]
    return {"groups": [{"name": g, "rule_ids": groups[g]} for g in order if g in groups], "issues": issues}
