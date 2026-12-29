"""Phase 6: the built-in assistant engine. No model, no internet: it recognises what is being asked (English, Tamil,
Hindi), calls the tools, and fills an answer template with the tools' own values. Anything it cannot match to a
tool it refuses, and says what it can answer instead.

This is the default provider and the floor the model providers fall back to. Its limits are real: it understands
the phrasings it has patterns for, not free conversation, and it answers one question at a time.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from backend.app.assistant.tools import Ctx, run_tool, _data_starts
from backend.app.models import AlertRule, Camera

# -- language ---------------------------------------------------------------------------------------------------
TAMIL = re.compile(r"[\u0B80-\u0BFF]")
DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def detect_lang(text: str, hint: Optional[str] = None) -> str:
    if TAMIL.search(text or ""):
        return "ta"
    if DEVANAGARI.search(text or ""):
        return "hi"
    return "en"


def _has(q: str, *words: str) -> bool:
    return any(w in q for w in words)


def _rx(q: str, pattern: str) -> bool:
    return re.search(pattern, q) is not None


# -- vocabulary (lower-cased question text) ---------------------------------------------------------------------
W = {
    "other_org": ("next door", "other shop", "another shop", "competitor", "neighbour", "neighbor",
                  "பக்கத்து கடை", "மற்ற கடை", "दूसरी दुकान", "पड़ोस", "बगल की दुकान"),
    "identify": ("who is", "who was", "who's", "whose", "name of the", "recognise", "recognize", "identify",
                 "face of", "யார் அந்த", "அவர் யார்", "वह कौन", "कौन है वह", "कौन था"),
    "sensitive": ("emotion", "mood", "angry", "happy face", "gender", "age of", "religion", "caste",
                  "productivity score"),
    "accuse": ("stealing", "steal", "stole", "theft", "thief", "thieves", "cheating", "cheated", "fraud", "culprit",
               "pilfer", "திருட", "ஏமாற்", "चोरी", "चोर", "धोखा"),
    "search": ("find", "search", "look for", "தேடு", "खोजो", "खोजें", "ढूंढो", "ढूँढो"),
    "checks": ("bill check", "gate check", "gate register", "pos check", "pos export", "void", "refund",
               "cash drawer", "drawer", "exception", "mismatch", "பில் சரிபார்", "கேட் பதிவேடு", "बिल जाँच",
               "बिल की जाँच", "गेट रजिस्टर"),
    "future": ("tomorrow", "next week", "next month", "next year", "predict", "forecast", "will be", "going to be",
               "will come", "நாளை", "வருவார்கள்", "கணி", "आने वाले", "अगले", "होगा", "होगी", "होंगे", "आएंगे",
               "अनुमान"),
    "business": ("sales", "sale ", "revenue", "profit", "income", "turnover", "money", "cash in", "bill amount",
                 " earn", "earned", "earning", "takings", "collection today", "how much did we make",
                 "how much did i make", "how much did the shop make", "சம்பாதி", "कमाया", "कमाए",
                 "salary", "stock level", "inventory", "price", "விற்பனை", "வருமானம்", "லாபம்", "பணம்", "बिक्री",
                 "कमाई", "मुनाफ", "सेल्स", "पैसे"),
    "off_topic": ("weather", "cricket", "news", "joke", "movie", "song", "recipe", "temperature outside",
                  "வானிலை", "मौसम", "क्रिकेट"),
    "how_many": ("how many", "how much", "count", "number of", "total", "எத்தனை", "எவ்வளவு", "कितने", "कितनी",
                 "कितना", "गिनती"),
    "today": ("today", "இன்று", "இன்னைக்கு", "आज"),
    "yesterday": ("yesterday", "நேற்று", "कल"),
    "week": ("this week", "week", "last 7 days", "past 7 days", "இந்த வாரம்", "வாரம்", "इस हफ्ते", "हफ्ते",
             "हफ़्ते", "सप्ताह"),
    "unsupported_period": ("this month", "last month", "this year", "last year", "இந்த மாதம்", "இந்த மாசம்",
                           "इस महीने", "पिछले महीने"),
    "camera": ("camera", "cam ", "கேமரா", "कैमरा", "कैमरे"),
    "cam_status": ("working", "offline", "online", "down", "status", "problem", "health", "broken", "connected",
                   "வேலை", "இயங்க", "இயங்கவில்லை", "ஆஃப்லைன", "ஆன்லைன",  # stems: Tamil adds case endings ("ஆஃப்லைனில்")
                   "बंद", "चालू", "काम", "ठीक",
                   "ऑफलाइन", "ऑनलाइन"),
    "busiest": ("busiest", "peak", "rush", "most busy", "which hour", "what time was", "crowd", "most activity",
                "most active", "most people", "அதிக கூட்ட",
                "கூட்டம்", "எந்த நேர", "भीड़", "भीड", "किस समय", "व्यस्त"),
    "latest": ("last ", "latest", "recent", "newest", "most recent", "கடைசி", "சமீப", "आखिरी", "पिछला",
               "पिछली", "हाल"),
    "clip": ("clip", "video", "recording", "footage", "கிளிப்", "வீடியோ", "क्लिप", "वीडियो"),
    "needs_look": ("need a look", "needs a look", "attention", "unrated", "not rated", "to review", "need review",
                   "need checking", "need to check", "should i check", "should i look",
                   "haven't reviewed", "have not reviewed", "not reviewed", "unreviewed", "not yet reviewed",
                   "haven't checked", "have not checked", "not checked yet", "pending review", "பார்க்க வேண்டிய",
                   "கவனிக்க", "देखने", "ध्यान"),
    "false_alarm": ("false alarm", "false alert", "wrong alert", "false", "தவறான", "गलत"),
    "correct": ("marked correct", "correct", "useful", "சரியான", "सही"),
    "rule": ("rule", "விதி", "நியதி", "नियम"),
    "on": (" on", "active", "enabled", "running", "இயக்கத்தில்", "चालू", "सक्रिय"),
    "channel": ("telegram", "email", "e-mail", "whatsapp", "notification", "notify me", "getting alerts",
                "get alerts", "receive alerts", "push", "browser alert", "டெலிகிராம்", "அறிவிப்பு", "மின்னஞ்சல்",
                "टेलीग्राम", "नोटिफिकेशन", "सूचना", "ईमेल"),
    "next": ("what should i do", "what should i fix", "fix first", "what needs fixing", "most urgent",
             "next step", "what next", "get started", "how do i start", "where do i start",
             "setup progress", "finish setup", "அடுத்து", "ஆரம்பிக்க", "आगे क्या", "शुरू कैसे", "अगला कदम"),
    "add_camera": ("add a camera", "add camera", "connect a camera", "connect my camera", "new camera",
                   "கேமரா சேர்", "கேமராவை இணை", "कैमरा जोड़", "कैमरा कैसे जोड़"),
    "explain": ("explain", "what does", "what is", "what's a", "meaning", "mean?", "means", "define", "why did",
                "why was", "விளக்க", "அர்த்தம்", "என்றால் என்ன", "समझा", "मतलब", "क्या है", "क्यों"),
    "this_event": ("this alert", "this event", "this one", "this clip", "this notice", "இந்த அலர்ட்",
                   "இந்த நிகழ்வு", "यह अलर्ट", "इस अलर्ट", "यह इवेंट"),
    "help": ("hi", "hello", "hey", "help", "what can you do", "who are you", "வணக்கம்", "உதவி", "नमस्ते",
             "मदद", "हेलो"),
    "crossings_total": ("crossed", "crossing", "counting line", "line cross"),
    "came_in": ("came in", "come in", "walked in", "entered", "customers", "visitors", "footfall", "people came",
                "வாடிக்கையாளர்", "வந்தார்கள்", "ग्राहक", "लोग आए"),
}

ACTION_START = re.compile(
    r"^(please |can you |could you |pls |kindly )?(create|make|add|set|delete|remove|turn|disable|enable|change|"
    r"edit|update|send|forward|share|notify|message|alert|mute|stop|start|invite|block)\b")
ACTION_TA = ("உருவாக்கு", "அனுப்பு", "நீக்கு", "நிறுத்து", "மாற்று")
ACTION_HI = ("बनाओ", "बनाइए", "बना दो", "भेजो", "भेजें", "भेज दो", "हटाओ", "बंद करो", "बदलो", "जोड़ो")

METRIC_WORDS = [
    ("line_cross", ("line crossing", "line cross", "counting line", "crossing")),
    ("after_hours", ("after hours", "after-hours")),
    ("queue_walkaway", ("walkaway", "walk away", "left the queue")),
    ("queue_surge", ("queue", "வரிசை", "कतार")),
    ("counter_unstaffed", ("unstaffed", "counter left", "no staff")),
    ("loitering", ("loiter",)),
    ("intrusion", ("intrusion", "intruder", "watched area", "trespass", "break-in", "break in", "broke in",
                   "burglar")),
    ("vehicle_gate_dwell", ("vehicle waiting", "gate dwell")),
    ("vehicle_gate_entry", ("vehicle at the gate", "gate entry", "vehicle")),
    ("camera_moved", ("camera moved", "camera was moved")),
    ("camera_blurred", ("blurred", "blur")),
    ("camera_dark_blocked", ("dark", "blocked")),
    ("camera_health", ("picture problem", "camera health", "health check")),
]

TYPE_WORDS = [
    ("intrusion", ("intrusion", "intruder", "trespass", "watched area", "break-in", "break in", "broke in",
                   "burglar", "ஊடுருவல்", "घुसपैठ")),
    ("after_hours", ("after hours", "after-hours", "night movement", "இரவு", "रात")),
    ("loitering", ("loiter", "waiting too long")),
    ("queue_surge", ("queue", "வரிசை", "कतार")),
    ("queue_walkaway", ("walkaway", "walk away", "left the queue")),
    ("counter_unstaffed", ("unstaffed", "no staff", "counter left")),
    ("vehicle_gate_entry", ("vehicle",)),
]

def _with_labels(pairs):
    from backend.app.event_search import EVENT_LABELS
    return [(t, words + ((EVENT_LABELS[t].lower(),) if t in EVENT_LABELS else ())) for t, words in pairs]


TYPE_WORDS = _with_labels(TYPE_WORDS)

# -- answer text ------------------------------------------------------------------------------------------------
TYPE_NAMES = {
    "ta": {"intrusion": "கண்காணிக்கும் பகுதியில் ஆள்", "after_hours": "நேரம் கழித்து நடமாட்டம்",
           "line_cross": "எண்ணும் கோட்டைக் கடந்தது", "loitering": "நீண்ட நேரம் காத்திருப்பு",
           "queue_surge": "நீண்ட வரிசை", "queue_walkaway": "வரிசையை விட்டு சென்றார்",
           "counter_unstaffed": "கவுண்டரில் ஆள் இல்லை", "camera_blurred": "கேமரா படம் மங்கல்",
           "camera_dark_blocked": "கேமரா இருட்டு / மறைப்பு", "camera_moved": "கேமரா நகர்த்தப்பட்டது",
           "camera_health": "கேமரா படப் பிரச்சனை", "test_alert": "சோதனை அலர்ட்"},
    "hi": {"intrusion": "निगरानी वाले हिस्से में कोई", "after_hours": "बंद समय के बाद हलचल",
           "line_cross": "गिनती की लाइन पार की", "loitering": "बहुत देर तक रुका",
           "queue_surge": "लंबी कतार", "queue_walkaway": "कतार छोड़कर गया",
           "counter_unstaffed": "काउंटर पर कोई नहीं", "camera_blurred": "कैमरा तस्वीर धुंधली",
           "camera_dark_blocked": "कैमरा अंधेरा / ढका हुआ", "camera_moved": "कैमरा हिलाया गया",
           "camera_health": "कैमरा तस्वीर में दिक्कत", "test_alert": "टेस्ट अलर्ट"},
}

PICTURE = {
    "en": {"blocked": "blocked", "dark": "dark", "blurred": "blurred", "moved": "moved", "frozen": "frozen"},
    "ta": {"blocked": "மறைக்கப்பட்டுள்ளது", "dark": "இருட்டு", "blurred": "மங்கல்", "moved": "நகர்த்தப்பட்டது",
           "frozen": "உறைந்துள்ளது"},
    "hi": {"blocked": "ढका हुआ", "dark": "अंधेरा", "blurred": "धुंधला", "moved": "हिलाया गया",
           "frozen": "रुका हुआ"},
}

T = {
    "en": {
        "today": "today", "yesterday": "yesterday", "week": "this week ({first} to {last})",
        "total": "{period_cap}: {total} {ev_w} — {det} {det_w}, {notices} {notice_w}.",
        "total_cam": "{period_cap} on {camera}: {total} {ev_w} — {det} {det_w}, {notices} {notice_w}.",
        "type_count": "{period_cap}: {n} {ev_w} of “{what}”.",
        "type_none": "{period_cap}: no events of “{what}”.",
        "false": "{period_cap}: {n} {det_w} {was} marked false alarm ({c} correct, {u} not rated yet).",
        "correct": "{period_cap}: {n} {det_w} {was} marked correct ({f} false alarm, {u} not rated yet).",
        "busiest": "The busiest hour {period} was {frm}–{to}, with {n} {det_w}.",
        "no_detections": "There were no detections {period}, so there is no busiest hour.",
        "crossings": "{period_cap}: {total} counting-line crossings ({i} in, {o} out).",
        "came_in": "{period_cap}: {i} counting-line crossings going in ({o} going out). This counts crossings, "
                   "not unique customers: one person walking in twice counts twice.",
        "no_crossings": "No counting-line crossings were recorded {period}. CamTrack counts people only where a "
                        "counting line is drawn on a camera.",
        "top_camera": "{camera} had the most events {period}: {n}.",
        "no_events": "No events were recorded {period}.",
        "latest": "The last alert was {what} on {camera} at {time} ({day}).",
        "latest_clip": "The latest clip is {what} on {camera} at {time} ({day}). Open it in Alerts & Clips.",
        "no_latest": "No alerts in the last {days} days.",
        "no_clip": "No clips in the last {days} days.",
        "needs_look": "{n} important {alert_w} {are} not rated yet: {items}. Mark each Correct or False alarm.",
        "needs_none": "No important alerts are waiting: every high-severity alert from the last {days} days is "
                      "rated.",
        "checks": "{n} bill and gate {check_w} {need} a look. Listed so far: {items}. Each one is listed for you "
                  "to look at the footage, not an accusation. Open Bill & gate checks.",
        "checks_none": "No bill or gate checks need a look. Listed so far: {items}.",
        "checks_empty": "There are no bill or gate checks yet. Import a POS export or the gate register on the "
                        "Bill & gate checks page.",
        "checks_denied": "Only the owner or a manager can see bill and gate checks.",
        "search_found": "{n} {event_w} matched ({filters}). Latest: {items}. Open the search results to see all.",
        "search_none": "No events matched ({filters}).",
        "search_unclear": "I could not turn that into a search. Try a camera name, a time (yesterday evening) or "
                          "what happened (vehicle, queue, counter empty).",
        "search_skipped": " I could not use: {words}.",
        "search_denied": "Searching by number plate is for the owner or a manager.",
        "cams_all_ok": "{total} of {total} cameras are online, and the picture check found no problems.",
        "cams_summary": "{online} of {total} cameras are online.",
        "cams_offline": "Offline: {items}.",
        "cams_picture": "Picture problem: {items}.",
        "cams_count": "You have {total} cameras: {names}.",
        "cams_none": "No cameras are added yet. Open Add camera to connect your first one.",
        "last_seen": "last seen {time}",
        "pc_offline": "Shop PC “{name}” is not sending updates (last heard {time}).",
        "pc_never": "Shop PC “{name}” has not connected yet.",
        "notices": "Camera notices {period}: {items}.",
        "notices_none": "The camera picture check found nothing {period}.",
        "chan_ready": "{name} is set up and ready.",
        "chan_off": "{name} is set up but turned off.",
        "chan_not_ready": "{name} is not ready: {why}.",
        "chan_missing": "{name} is not set up yet. Add it in Settings.",
        "whatsapp": "WhatsApp alerts are not available yet. Telegram, email and browser alerts are.",
        "rules_on": "Rules that are on: {names}.",
        "rules_none_on": "No rules are on. Turn one on in Rules.",
        "rules_off_count": "{n} more {rule_w} {are} off.",
        "rule_sent": "{name} sent {sent} alert {msg_w} in the last {days} days, about {events} {ev_w} "
                     "({c} rated correct, {f} false alarm, {u} not rated).",
        "rule_false": "{name} has the most false alarms: {f} in the last {days} days ({c} rated correct).",
        "rule_false_none": "No rule has an alert marked false alarm in the last {days} days.",
        "rules_list": "{n} rules: {items}.",
        "metric": "{name}: {definition} Counted in {unit}. Comes from: {source}. Status: {status}.",
        "event": "{what} on {camera} at {time} ({day}), severity {severity}. Your rating: {rating}.",
        "event_meaning": "What it means: {definition}",
        "event_sent": "Alert messages: {items}.",
        "event_no_msgs": "No alert message was sent for it: no rule matched it, or it is a camera notice.",
        "sent_item": "{rule} → {channel}: sent",
        "sent_secs": " in {s} s",
        "held_item": "{rule} → {channel}: held back ({why})",
        "failed_item": "{rule} → {channel}: failed",
        "step": {
            "shop_pc": "Next: pair a shop PC. Install the CamTrack agent on a computer at the shop and enter "
                       "its pairing code in Cameras & Sites.",
            "camera": "Next: add your first camera. Open Add camera.",
            "cameras_online": "Next: {items} is offline. Check its power and network cable, then look at Cameras "
                              "& Sites.",
            "picture_ok": "Next: {items} has a picture problem. Clean the lens or fix the camera's position.",
            "alert_channel": "Next: choose where alerts go. Add Telegram in Settings.",
            "rule": "Next: turn on an alert rule in Rules.",
            "test_alert": "Next: send a test alert from Cameras & Sites to check your phone gets it.",
            "rate_alerts": "Next: mark a few alerts Correct or False alarm in Alerts & Clips, so CamTrack can "
                           "measure how accurate it is for your shop.",
            "done": "Setup is complete: cameras online, alerts set up and rated. Ask me about today's events.",
        },
        "add_camera": "Open Add camera (Cameras & Sites → + Add camera). The shop PC searches your shop network "
                      "for cameras; pick yours and type its password yourself. CamTrack checks the picture "
                      "before saving.",
        "help": "I answer from your CamTrack data: camera status, counts for today, yesterday or this week, the "
                "busiest hour, the latest alerts and clips, your rules and where alerts are sent. Try “How many "
                "events today?” or “Are my cameras working?”",
        "refuse": {
            "other_org": "I can only see your own shop's data, not other shops'.",
            "identify": "I can't identify people. CamTrack does not recognise faces or names. I can show you the "
                        "clip so you can look yourself.",
            "sensitive": "CamTrack does not measure that (faces, mood, age or similar). I won't guess.",
            "accuse": "CamTrack can't tell whether anyone stole or cheated, and I won't guess. It lists moments where "
                      "the bill or gate register and the camera disagree, so you can look at the footage yourself "
                      "on the Bill & gate checks page.",
            "future": "I can't predict the future. I only tell you what CamTrack has already recorded.",
            "business": "CamTrack has no sales or money data, so I don't know. I can tell you about events, "
                        "cameras and alerts.",
            "off_topic": "I only answer questions about your CamTrack cameras, events and alerts.",
            "action": "I can't create or change rules, or send alerts to new people, myself. You can do that on "
                      "the {page} page, where you confirm every change.",
            "no_data": "I have no data for that time. Your CamTrack records start on {start}.",
            "unsupported_period": "I can count by day or by week. For other dates, filter in Alerts & Clips.",
            "needs_event": "Open an alert first (Alerts & Clips → Details), then ask me to explain it.",
            "event_missing": "I couldn't find that alert in your shop's records.",
            "unknown_metric": "I don't know that measurement. CamTrack measures: {items}.",
            "unknown_camera": "I couldn't find a camera called “{name}”. Your cameras: {items}.",
            "dont_know": "I don't know that from your CamTrack data. I can answer: camera status, counts for "
                         "today or this week, the busiest hour, latest alerts and clips, rules and alert settings.",
        },
    },
    "ta": {
        "today": "இன்று", "yesterday": "நேற்று", "week": "இந்த வாரம் ({first} – {last})",
        "total": "{period_cap}: {total} நிகழ்வுகள் — {det} கண்டறிதல்கள், {notices} கேமரா அறிவிப்புகள்.",
        "total_cam": "{period_cap} {camera} கேமராவில்: {total} நிகழ்வுகள் — {det} கண்டறிதல்கள், {notices} கேமரா "
                     "அறிவிப்புகள்.",
        "type_count": "{period_cap}: {what} — {n}.",
        "type_none": "{period_cap}: {what} நிகழ்வுகள் இல்லை.",
        "false": "{period_cap}: {n} கண்டறிதல்கள் தவறான அலர்ட் எனக் குறிக்கப்பட்டன ({c} சரி, {u} இன்னும் "
                 "குறிக்கவில்லை).",
        "correct": "{period_cap}: {n} கண்டறிதல்கள் சரி எனக் குறிக்கப்பட்டன ({f} தவறு, {u} இன்னும் குறிக்கவில்லை).",
        "busiest": "{period} அதிக கூட்டமான நேரம் {frm}–{to}: {n} கண்டறிதல்கள்.",
        "no_detections": "{period} கண்டறிதல்கள் எதுவும் இல்லை, அதனால் கூட்டமான நேரம் இல்லை.",
        "crossings": "{period_cap}: எண்ணும் கோட்டை {total} முறை கடந்தனர் (உள்ளே {i}, வெளியே {o}).",
        "came_in": "{period_cap}: எண்ணும் கோட்டை உள்ளே {i} முறை கடந்தனர் (வெளியே {o}). இது கடந்த எண்ணிக்கை, "
                   "தனித்தனி வாடிக்கையாளர்கள் அல்ல.",
        "no_crossings": "{period} எண்ணும் கோட்டைக் கடந்தது பதிவாகவில்லை. கேமராவில் எண்ணும் கோடு வரைந்த இடத்தில் "
                        "மட்டுமே CamTrack ஆட்களை எண்ணும்.",
        "top_camera": "{period} அதிக நிகழ்வுகள் {camera} கேமராவில்: {n}.",
        "no_events": "{period} நிகழ்வுகள் எதுவும் பதிவாகவில்லை.",
        "latest": "கடைசி அலர்ட்: {what}, {camera} கேமரா, {day} {time}.",
        "latest_clip": "சமீபத்திய கிளிப்: {what}, {camera} கேமரா, {day} {time}. Alerts & Clips-இல் திறக்கவும்.",
        "no_latest": "கடந்த {days} நாட்களில் அலர்ட் இல்லை.",
        "no_clip": "கடந்த {days} நாட்களில் கிளிப் இல்லை.",
        "needs_look": "{n} முக்கிய அலர்ட்கள் இன்னும் குறிக்கப்படவில்லை: {items}.",
        "needs_none": "பார்க்க வேண்டிய முக்கிய அலர்ட் இல்லை: கடந்த {days} நாட்களின் எல்லா முக்கிய அலர்ட்களும் "
                      "குறிக்கப்பட்டுள்ளன.",
        "checks": "{n} பில் / கேட் சரிபார்ப்புகளைப் பார்க்க வேண்டும். இதுவரை பட்டியலிட்டவை: {items}. இது குற்றச்சாட்டு "
                  "அல்ல; வீடியோவை நீங்களே பார்க்கவே பட்டியலிடப்படுகிறது. Bill & gate checks பக்கத்தைத் திறக்கவும்.",
        "checks_none": "பார்க்க வேண்டிய பில் / கேட் சரிபார்ப்பு இல்லை. இதுவரை பட்டியலிட்டவை: {items}.",
        "checks_empty": "இன்னும் பில் / கேட் சரிபார்ப்பு இல்லை. Bill & gate checks பக்கத்தில் POS கோப்பு அல்லது கேட் "
                        "பதிவேட்டை ஏற்றவும்.",
        "checks_denied": "பில் / கேட் சரிபார்ப்புகளை உரிமையாளர் அல்லது மேலாளர் மட்டுமே பார்க்க முடியும்.",
        "search_found": "{n} நிகழ்வுகள் பொருந்தின ({filters}). சமீபத்தியவை: {items}. எல்லாவற்றையும் பார்க்க தேடல் "
                        "முடிவுகளைத் திறக்கவும்.",
        "search_none": "எந்த நிகழ்வும் பொருந்தவில்லை ({filters}).",
        "search_unclear": "இதைத் தேடலாக மாற்ற முடியவில்லை. கேமரா பெயர், நேரம் (நேற்று மாலை) அல்லது என்ன நடந்தது "
                          "(வாகனம், வரிசை) என்று எழுதுங்கள்.",
        "search_skipped": " பயன்படுத்த முடியாத சொற்கள்: {words}.",
        "search_denied": "நம்பர் பிளேட் மூலம் தேட உரிமையாளர் அல்லது மேலாளருக்கு மட்டுமே அனுமதி.",
        "cams_all_ok": "{total} கேமராக்களில் {total} இயங்குகின்றன, படச் சோதனையில் பிரச்சனை இல்லை.",
        "cams_summary": "{total} கேமராக்களில் {online} இயங்குகின்றன.",
        "cams_offline": "இயங்காதவை: {items}.",
        "cams_picture": "படத்தில் பிரச்சனை: {items}.",
        "cams_count": "உங்களிடம் {total} கேமராக்கள்: {names}.",
        "cams_none": "இன்னும் கேமரா சேர்க்கப்படவில்லை. Add camera-வைத் திறக்கவும்.",
        "last_seen": "கடைசியாக {time}",
        "pc_offline": "கடை PC “{name}” தகவல் அனுப்பவில்லை (கடைசியாக {time}).",
        "pc_never": "கடை PC “{name}” இன்னும் இணைக்கப்படவில்லை.",
        "notices": "{period} கேமரா அறிவிப்புகள்: {items}.",
        "notices_none": "{period} கேமரா படச் சோதனையில் பிரச்சனை இல்லை.",
        "chan_ready": "{name} அமைக்கப்பட்டு தயாராக உள்ளது.",
        "chan_off": "{name} அமைக்கப்பட்டுள்ளது, ஆனால் அணைக்கப்பட்டுள்ளது.",
        "chan_not_ready": "{name} தயாராக இல்லை: {why}.",
        "chan_missing": "{name} இன்னும் அமைக்கப்படவில்லை. Settings-இல் சேர்க்கவும்.",
        "whatsapp": "WhatsApp அலர்ட் இன்னும் கிடைக்கவில்லை. Telegram, மின்னஞ்சல், பிரௌசர் அலர்ட் உள்ளன.",
        "rules_on": "இயக்கத்தில் உள்ள விதிகள்: {names}.",
        "rules_none_on": "எந்த விதியும் இயக்கத்தில் இல்லை. Rules-இல் ஒன்றை இயக்கவும்.",
        "rules_off_count": "மேலும் {n} விதிகள் அணைக்கப்பட்டுள்ளன.",
        "rule_sent": "{name} கடந்த {days} நாட்களில் {sent} அலர்ட் செய்திகள் அனுப்பியது, சுமார் {events} நிகழ்வுகள் "
                     "({c} சரி, {f} தவறு, {u} குறிக்கவில்லை).",
        "rule_false": "அதிக தவறான அலர்ட்: {name} — கடந்த {days} நாட்களில் {f} ({c} சரி).",
        "rule_false_none": "கடந்த {days} நாட்களில் எந்த விதியின் அலர்ட்டும் தவறு எனக் குறிக்கப்படவில்லை.",
        "rules_list": "{n} விதிகள்: {items}.",
        "metric": "{name}: {definition} அளவு: {unit}. மூலம்: {source}. நிலை: {status}.",
        "event": "{what}, {camera} கேமரா, {day} {time}, முக்கியத்துவம் {severity}. உங்கள் குறிப்பு: {rating}.",
        "event_meaning": "இதன் அர்த்தம்: {definition}",
        "event_sent": "அலர்ட் செய்திகள்: {items}.",
        "event_no_msgs": "இதற்கு அலர்ட் செய்தி அனுப்பப்படவில்லை: எந்த விதியும் பொருந்தவில்லை, அல்லது இது கேமரா "
                         "அறிவிப்பு.",
        "sent_item": "{rule} → {channel}: அனுப்பப்பட்டது",
        "sent_secs": " ({s} வினாடி)",
        "held_item": "{rule} → {channel}: நிறுத்தி வைக்கப்பட்டது ({why})",
        "failed_item": "{rule} → {channel}: தோல்வி",
        "step": {
            "shop_pc": "அடுத்து: கடை PC-யை இணைக்கவும். கடையில் உள்ள கணினியில் CamTrack agent-ஐ நிறுவி, Cameras & "
                       "Sites-இல் இணைப்புக் குறியீட்டை உள்ளிடவும்.",
            "camera": "அடுத்து: முதல் கேமராவைச் சேர்க்கவும். Add camera-வைத் திறக்கவும்.",
            "cameras_online": "அடுத்து: {items} கேமரா இயங்கவில்லை. அதன் மின்சாரம் மற்றும் நெட்வொர்க் கேபிளைச் "
                              "சரிபார்க்கவும்.",
            "picture_ok": "அடுத்து: {items} கேமராவின் படத்தில் பிரச்சனை. லென்ஸைச் சுத்தம் செய்யவும் அல்லது "
                          "கேமராவைச் சரியாக வைக்கவும்.",
            "alert_channel": "அடுத்து: அலர்ட் எங்கே வர வேண்டும் என்று அமைக்கவும். Settings-இல் Telegram "
                             "சேர்க்கவும்.",
            "rule": "அடுத்து: Rules-இல் ஒரு அலர்ட் விதியை இயக்கவும்.",
            "test_alert": "அடுத்து: Cameras & Sites-இல் சோதனை அலர்ட் அனுப்பி உங்கள் போனுக்கு வருகிறதா பாருங்கள்.",
            "rate_alerts": "அடுத்து: Alerts & Clips-இல் சில அலர்ட்களை சரி அல்லது தவறு எனக் குறிக்கவும்.",
            "done": "அமைப்பு முடிந்தது. இன்றைய நிகழ்வுகள் பற்றி என்னிடம் கேளுங்கள்.",
        },
        "add_camera": "Add camera-வைத் திறக்கவும் (Cameras & Sites → + Add camera). கடை PC உங்கள் நெட்வொர்க்கில் "
                      "கேமராக்களைத் தேடும்; உங்கள் கேமராவைத் தேர்ந்தெடுத்து அதன் கடவுச்சொல்லை நீங்களே உள்ளிடவும்.",
        "help": "உங்கள் CamTrack தரவிலிருந்து பதில் சொல்வேன்: கேமரா நிலை, இன்று / நேற்று / இந்த வார எண்ணிக்கை, "
                "கூட்டமான நேரம், சமீபத்திய அலர்ட்கள், விதிகள், அலர்ட் அமைப்புகள். உதாரணம்: “இன்று எத்தனை "
                "நிகழ்வுகள்?”",
        "refuse": {
            "other_org": "உங்கள் கடையின் தரவை மட்டுமே என்னால் பார்க்க முடியும்.",
            "identify": "ஆட்களை அடையாளம் காண என்னால் முடியாது. கிளிப்பைக் காட்டுகிறேன், நீங்களே பாருங்கள்.",
            "sensitive": "CamTrack அதை அளவிடுவதில்லை. நான் ஊகிக்க மாட்டேன்.",
            "accuse": "யாராவது திருடினார்களா என்று CamTrack-ஆல் சொல்ல முடியாது, நான் ஊகிக்க மாட்டேன். பில் அல்லது கேட் "
                      "பதிவேடும் கேமராவும் ஒத்துப்போகாத நேரங்களை மட்டும் பட்டியலிடும்; Bill & gate checks பக்கத்தில் "
                      "வீடியோவை நீங்களே பாருங்கள்.",
            "future": "எதிர்காலத்தைக் கணிக்க என்னால் முடியாது. CamTrack ஏற்கனவே பதிவு செய்ததை மட்டுமே சொல்வேன்.",
            "business": "விற்பனை / பண விவரங்கள் CamTrack-இல் இல்லை, அதனால் எனக்குத் தெரியாது.",
            "off_topic": "உங்கள் CamTrack கேமரா, நிகழ்வுகள், அலர்ட்கள் பற்றி மட்டுமே பதில் சொல்வேன்.",
            "action": "விதிகளை உருவாக்கவோ மாற்றவோ, புதிய நபர்களுக்கு அலர்ட் அனுப்பவோ என்னால் முடியாது. {page} "
                      "பக்கத்தில் நீங்களே உறுதிசெய்து செய்யலாம்.",
            "no_data": "அந்த நேரத்திற்கான தரவு என்னிடம் இல்லை. உங்கள் CamTrack பதிவுகள் {start} முதல் உள்ளன.",
            "unsupported_period": "நாள் அல்லது வாரம் வாரியாக மட்டுமே எண்ணுவேன். மற்ற தேதிகளுக்கு Alerts & Clips-இல் "
                                  "வடிகட்டவும்.",
            "needs_event": "முதலில் ஒரு அலர்ட்டைத் திறக்கவும் (Alerts & Clips → Details), பிறகு விளக்கக் கேளுங்கள்.",
            "event_missing": "அந்த அலர்ட் உங்கள் பதிவுகளில் இல்லை.",
            "unknown_metric": "அந்த அளவீடு எனக்குத் தெரியாது. CamTrack அளவிடுவது: {items}.",
            "unknown_camera": "“{name}” என்ற கேமரா இல்லை. உங்கள் கேமராக்கள்: {items}.",
            "dont_know": "மன்னிக்கவும், இது உங்கள் CamTrack தரவில் இல்லை. கேமரா நிலை, இன்று / இந்த வார எண்ணிக்கை, "
                         "கூட்டமான நேரம், சமீபத்திய அலர்ட்கள், விதிகள் பற்றிக் கேட்கலாம்.",
        },
    },
    "hi": {
        "today": "आज", "yesterday": "कल", "week": "इस हफ्ते ({first} – {last})",
        "total": "{period_cap}: {total} इवेंट — {det} डिटेक्शन, {notices} कैमरा सूचनाएँ।",
        "total_cam": "{period_cap} कैमरा {camera} पर: {total} इवेंट — {det} डिटेक्शन, {notices} कैमरा सूचनाएँ।",
        "type_count": "{period_cap}: {what} — {n}।",
        "type_none": "{period_cap}: {what} का कोई इवेंट नहीं।",
        "false": "{period_cap}: {n} डिटेक्शन गलत अलर्ट मार्क हुए ({c} सही, {u} अभी मार्क नहीं हुए)।",
        "correct": "{period_cap}: {n} डिटेक्शन सही मार्क हुए ({f} गलत, {u} अभी मार्क नहीं हुए)।",
        "busiest": "{period} सबसे ज़्यादा भीड़ {frm}–{to} के बीच थी: {n} डिटेक्शन।",
        "no_detections": "{period} कोई डिटेक्शन नहीं हुआ, इसलिए भीड़ का समय नहीं है।",
        "crossings": "{period_cap}: गिनती की लाइन {total} बार पार हुई ({i} अंदर, {o} बाहर)।",
        "came_in": "{period_cap}: गिनती की लाइन {i} बार अंदर की ओर पार हुई ({o} बाहर)। यह पार करने की गिनती है, "
                   "अलग-अलग ग्राहकों की नहीं।",
        "no_crossings": "{period} गिनती की लाइन पार होना दर्ज नहीं हुआ। CamTrack सिर्फ़ वहीं लोग गिनता है जहाँ कैमरे "
                        "पर गिनती की लाइन बनी हो।",
        "top_camera": "{period} सबसे ज़्यादा इवेंट कैमरा {camera} पर: {n}।",
        "no_events": "{period} कोई इवेंट दर्ज नहीं हुआ।",
        "latest": "आखिरी अलर्ट: {what}, कैमरा {camera}, {day} {time}।",
        "latest_clip": "सबसे नई क्लिप: {what}, कैमरा {camera}, {day} {time}। Alerts & Clips में खोलें।",
        "no_latest": "पिछले {days} दिनों में कोई अलर्ट नहीं।",
        "no_clip": "पिछले {days} दिनों में कोई क्लिप नहीं।",
        "needs_look": "{n} ज़रूरी अलर्ट अभी मार्क नहीं हुए: {items}।",
        "needs_none": "कोई ज़रूरी अलर्ट बाकी नहीं: पिछले {days} दिनों के सभी ज़रूरी अलर्ट मार्क हो चुके हैं।",
        "checks": "{n} बिल और गेट जाँच देखनी बाकी हैं। अब तक सूची में: {items}। यह आरोप नहीं है; यह इसलिए दिखाया "
                  "जाता है ताकि आप खुद वीडियो देख सकें। Bill & gate checks पेज खोलें।",
        "checks_none": "कोई बिल या गेट जाँच देखनी बाकी नहीं। अब तक सूची में: {items}।",
        "checks_empty": "अभी कोई बिल या गेट जाँच नहीं है। Bill & gate checks पेज पर POS फ़ाइल या गेट रजिस्टर "
                        "डालें।",
        "checks_denied": "बिल और गेट जाँच सिर्फ़ मालिक या मैनेजर देख सकते हैं।",
        "search_found": "{n} इवेंट मिले ({filters})। सबसे नए: {items}। सब देखने के लिए खोज के नतीजे खोलें।",
        "search_none": "कोई इवेंट नहीं मिला ({filters})।",
        "search_unclear": "इसे खोज में नहीं बदल सका। कैमरे का नाम, समय (कल शाम) या क्या हुआ (गाड़ी, कतार) लिखें।",
        "search_skipped": " ये शब्द इस्तेमाल नहीं कर सका: {words}।",
        "search_denied": "नंबर प्लेट से खोज सिर्फ़ मालिक या मैनेजर कर सकते हैं।",
        "cams_all_ok": "{total} में से {total} कैमरे चालू हैं, तस्वीर जाँच में कोई दिक्कत नहीं।",
        "cams_summary": "{total} में से {online} कैमरे चालू हैं।",
        "cams_offline": "बंद: {items}।",
        "cams_picture": "तस्वीर में दिक्कत: {items}।",
        "cams_count": "आपके {total} कैमरे हैं: {names}।",
        "cams_none": "अभी कोई कैमरा नहीं जोड़ा गया। Add camera खोलें।",
        "last_seen": "आखिरी बार {time}",
        "pc_offline": "दुकान का PC “{name}” अपडेट नहीं भेज रहा (आखिरी बार {time})।",
        "pc_never": "दुकान का PC “{name}” अभी तक जुड़ा नहीं है।",
        "notices": "{period} कैमरा सूचनाएँ: {items}।",
        "notices_none": "{period} कैमरा तस्वीर जाँच में कुछ नहीं मिला।",
        "chan_ready": "{name} सेट है और तैयार है।",
        "chan_off": "{name} सेट है, पर बंद है।",
        "chan_not_ready": "{name} तैयार नहीं: {why}।",
        "chan_missing": "{name} अभी सेट नहीं है। Settings में जोड़ें।",
        "whatsapp": "WhatsApp अलर्ट अभी उपलब्ध नहीं हैं। Telegram, ईमेल और ब्राउज़र अलर्ट उपलब्ध हैं।",
        "rules_on": "चालू नियम: {names}।",
        "rules_none_on": "कोई नियम चालू नहीं है। Rules में एक चालू करें।",
        "rules_off_count": "{n} और नियम बंद हैं।",
        "rule_sent": "{name} ने पिछले {days} दिनों में {sent} अलर्ट मैसेज भेजे, लगभग {events} इवेंट ({c} सही, {f} "
                     "गलत, {u} मार्क नहीं)।",
        "rule_false": "सबसे ज़्यादा गलत अलर्ट: {name} — पिछले {days} दिनों में {f} ({c} सही)।",
        "rule_false_none": "पिछले {days} दिनों में किसी नियम का अलर्ट गलत मार्क नहीं हुआ।",
        "rules_list": "{n} नियम: {items}।",
        "metric": "{name}: {definition} गिनती: {unit}। स्रोत: {source}। स्थिति: {status}।",
        "event": "{what}, कैमरा {camera}, {day} {time}, गंभीरता {severity}। आपकी रेटिंग: {rating}।",
        "event_meaning": "इसका मतलब: {definition}",
        "event_sent": "अलर्ट मैसेज: {items}।",
        "event_no_msgs": "इसके लिए कोई अलर्ट मैसेज नहीं गया: कोई नियम मेल नहीं खाया, या यह कैमरा सूचना है।",
        "sent_item": "{rule} → {channel}: भेजा गया",
        "sent_secs": " ({s} सेकंड में)",
        "held_item": "{rule} → {channel}: रोका गया ({why})",
        "failed_item": "{rule} → {channel}: नहीं भेजा जा सका",
        "step": {
            "shop_pc": "अगला कदम: दुकान का PC जोड़ें। दुकान के कंप्यूटर पर CamTrack agent इंस्टॉल करें और Cameras & "
                       "Sites में पेयरिंग कोड डालें।",
            "camera": "अगला कदम: पहला कैमरा जोड़ें। Add camera खोलें।",
            "cameras_online": "अगला कदम: कैमरा {items} बंद है। उसकी बिजली और नेटवर्क केबल जाँचें।",
            "picture_ok": "अगला कदम: कैमरा {items} की तस्वीर में दिक्कत है। लेंस साफ़ करें या कैमरा ठीक से लगाएँ।",
            "alert_channel": "अगला कदम: अलर्ट कहाँ आएँ, यह चुनें। Settings में Telegram जोड़ें।",
            "rule": "अगला कदम: Rules में एक अलर्ट नियम चालू करें।",
            "test_alert": "अगला कदम: Cameras & Sites से टेस्ट अलर्ट भेजकर देखें कि फ़ोन पर आता है।",
            "rate_alerts": "अगला कदम: Alerts & Clips में कुछ अलर्ट सही या गलत मार्क करें।",
            "done": "सेटअप पूरा है। आज के इवेंट के बारे में पूछें।",
        },
        "add_camera": "Add camera खोलें (Cameras & Sites → + Add camera)। दुकान का PC आपके नेटवर्क पर कैमरे खोजेगा; "
                      "अपना कैमरा चुनें और उसका पासवर्ड खुद डालें।",
        "help": "मैं आपके CamTrack डेटा से जवाब देता हूँ: कैमरों की स्थिति, आज / कल / इस हफ्ते की गिनती, भीड़ का "
                "समय, ताज़ा अलर्ट और क्लिप, नियम और अलर्ट सेटिंग। पूछकर देखें: “आज कितने इवेंट हुए?”",
        "refuse": {
            "other_org": "मैं सिर्फ़ आपकी दुकान का डेटा देख सकता हूँ, दूसरी दुकानों का नहीं।",
            "identify": "मैं लोगों की पहचान नहीं कर सकता। मैं क्लिप दिखा सकता हूँ, आप खुद देख लें।",
            "sensitive": "CamTrack यह नहीं मापता। मैं अंदाज़ा नहीं लगाऊँगा।",
            "accuse": "CamTrack यह नहीं बता सकता कि किसी ने चोरी या धोखा किया या नहीं, और मैं अंदाज़ा नहीं लगाऊँगा। "
                      "यह सिर्फ़ वे पल दिखाता है जब बिल या गेट रजिस्टर और कैमरा मेल नहीं खाते, ताकि आप Bill & gate "
                      "checks पेज पर खुद वीडियो देख सकें।",
            "future": "मैं भविष्य का अनुमान नहीं लगा सकता। मैं सिर्फ़ वही बताता हूँ जो CamTrack ने दर्ज किया है।",
            "business": "बिक्री या पैसों का डेटा CamTrack में नहीं है, इसलिए मुझे नहीं पता।",
            "off_topic": "मैं सिर्फ़ आपके CamTrack कैमरों, इवेंट और अलर्ट के बारे में जवाब देता हूँ।",
            "action": "मैं खुद नियम नहीं बना या बदल सकता, न नए लोगों को अलर्ट भेज सकता हूँ। आप {page} पेज पर "
                      "पुष्टि करके यह कर सकते हैं।",
            "no_data": "उस समय का डेटा मेरे पास नहीं है। आपके CamTrack रिकॉर्ड {start} से शुरू होते हैं।",
            "unsupported_period": "मैं दिन या हफ्ते के हिसाब से गिनता हूँ। दूसरी तारीखों के लिए Alerts & Clips में "
                                  "फ़िल्टर करें।",
            "needs_event": "पहले कोई अलर्ट खोलें (Alerts & Clips → Details), फिर समझाने को कहें।",
            "event_missing": "वह अलर्ट आपके रिकॉर्ड में नहीं मिला।",
            "unknown_metric": "मुझे यह माप नहीं पता। CamTrack ये मापता है: {items}।",
            "unknown_camera": "“{name}” नाम का कैमरा नहीं मिला। आपके कैमरे: {items}।",
            "dont_know": "माफ़ कीजिए, यह आपके CamTrack डेटा से पता नहीं चलता। आप कैमरों की स्थिति, आज / इस हफ्ते "
                         "की गिनती, भीड़ का समय, ताज़ा अलर्ट, नियम पूछ सकते हैं।",
        },
    },
}

STATUS_WORDS = {
    "en": {"REAL": "REAL (proven on real cameras)", "BETA": "BETA (partly proven)",
           "EXPERIMENTAL": "EXPERIMENTAL (not yet proven on real cameras)"},
    "ta": {"REAL": "REAL (உண்மையான கேமராக்களில் நிரூபிக்கப்பட்டது)", "BETA": "BETA (பகுதி நிரூபணம்)",
           "EXPERIMENTAL": "EXPERIMENTAL (இன்னும் நிரூபிக்கப்படவில்லை)"},
    "hi": {"REAL": "REAL (असली कैमरों पर साबित)", "BETA": "BETA (आंशिक रूप से साबित)",
           "EXPERIMENTAL": "EXPERIMENTAL (अभी साबित नहीं)"},
}
RATING_WORDS = {"ta": {"correct": "சரி", "false alarm": "தவறு", "not rated": "குறிக்கவில்லை"},
                "hi": {"correct": "सही", "false alarm": "गलत", "not rated": "मार्क नहीं"}}
CHANNEL_NAMES = {"telegram": "Telegram", "email": "Email", "web_push": "Browser alerts"}


class Turn:
    """One question's work: the tools called (with their full results, for the grounding check) and the reply."""

    def __init__(self, ctx: Ctx, lang: str):
        self.ctx, self.lang = ctx, lang
        self.calls: list[dict[str, Any]] = []

    def tool(self, name: str, **args: Any) -> dict[str, Any]:
        result = run_tool(self.ctx, name, args)
        self.calls.append({"name": name, "args": args, "result": result})
        return result

    def t(self, key: str) -> Any:
        return T[self.lang][key]

    def what(self, row: dict[str, Any]) -> str:
        return TYPE_NAMES.get(self.lang, {}).get(row.get("type", ""), row.get("what", ""))

    def done(self, text: str, intent: str, sources: Optional[list[dict[str, str]]] = None) -> dict[str, Any]:
        return {"answer": text, "refused": False, "reason": None, "intent": intent, "calls": self.calls,
                "extra_sources": sources or []}

    def refuse(self, reason: str, **fmt: Any) -> dict[str, Any]:
        page = {"action": [{"label": fmt.get("page", "Rules"), "href": "/rules" if fmt.get("page") != "Settings"
                            else "/settings"}],
                "needs_event": [{"label": "Alerts & Clips", "href": "/events"}],
                "unsupported_period": [{"label": "Alerts & Clips", "href": "/events"}]}.get(reason, [])
        return {"answer": T[self.lang]["refuse"][reason].format(**fmt), "refused": True, "reason": reason,
                "intent": "refuse", "calls": self.calls, "extra_sources": page}


def _period(q: str) -> tuple[str, str]:
    """(period, day) for period_summary. Week words win over today; default today."""
    if _has(q, *W["week"]):
        return "week", "today"
    if _has(q, *W["yesterday"]):
        return "day", "yesterday"
    return "day", "today"


def _period_words(turn: Turn, s: dict[str, Any], day: str) -> str:
    if s["period"] == "week":
        return turn.t("week").format(first=s["first_day"], last=s["last_day"])
    return turn.t("yesterday" if day == "yesterday" else "today")


def _w(n: Any) -> dict[str, str]:
    """English singular/plural words for a count (Tamil and Hindi templates do not use them)."""
    one = str(n) == "1"
    return {"ev_w": "event" if one else "events", "det_w": "detection" if one else "detections",
            "notice_w": "camera notice" if one else "camera notices", "alert_w": "alert" if one else "alerts",
            "rule_w": "rule" if one else "rules", "msg_w": "message" if one else "messages",
            "was": "was" if one else "were", "are": "is" if one else "are"}


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _camera_in(ctx: Ctx, q: str) -> Optional[str]:
    names = sorted((c.name for c in Camera.query.filter_by(organization_id=ctx.org_id).all()), key=len, reverse=True)
    return next((n for n in names if n.lower() in q), None)


def _join(items: list[str]) -> str:
    return ", ".join(items)


# -- intents ----------------------------------------------------------------------------------------------------
def _cameras(turn: Turn, q: str) -> dict[str, Any]:
    h = turn.tool("camera_health")
    t = turn.t
    if not h["cameras_total"]:
        return turn.done(t("cams_none"), "camera_health")
    if _has(q, *W["how_many"]) and not _has(q, "offline", "online", "working", "இயங்க", "बंद", "चालू"):
        names = _join([c["name"] for c in h["cameras"]])
        return turn.done(t("cams_count").format(total=h["cameras_total"], names=names), "camera_count")
    parts = []
    offline = [c for c in h["cameras"] if c["connection"] == "offline"]
    pics = [c for c in h["cameras"] if c["picture_problem"]]
    if not offline and not pics and len(h["online"]) == h["cameras_total"]:
        parts.append(t("cams_all_ok").format(total=h["cameras_total"]))
    else:
        parts.append(t("cams_summary").format(online=h["online_count"], total=h["cameras_total"]))
        if offline:
            parts.append(t("cams_offline").format(items=_join([
                c["name"] + (f" ({t('last_seen').format(time=c['last_seen'])})" if c["last_seen"] else "")
                for c in offline])))
        if pics:
            words = PICTURE[turn.lang]
            labels = [f"{c['name']} ({words.get(c['picture'], c['picture'])})" for c in pics]
            parts.append(t("cams_picture").format(items=_join(labels)))
    for pc in h["shop_pcs"]:
        if not pc["online"]:
            parts.append(t("pc_offline").format(name=pc["name"], time=pc["last_heard"]) if pc["last_heard"]
                         else t("pc_never").format(name=pc["name"]))
    return turn.done(" ".join(parts), "camera_health")


def _counts(turn: Turn, q: str) -> dict[str, Any]:
    t = turn.t
    period, day = _period(q)
    cam = _camera_in(turn.ctx, q)
    s = turn.tool("period_summary", period=period, day=day, **({"camera": cam} if cam else {}))
    if s.get("error") == "no_data_before_account":
        return turn.refuse("no_data", start=turn.tool("shop_info")["records_start"])
    if s.get("error"):
        return turn.refuse("dont_know")
    pw = _period_words(turn, s, day)
    fmt = {"period": pw, "period_cap": _cap(pw)}
    r = s["ratings"]
    if _has(q, *W["false_alarm"]):
        return turn.done(t("false").format(n=r["false_alarm"], c=r["correct"], u=r["not_rated"],
                                           **_w(r["false_alarm"]), **fmt),
                         "count_false")
    if _has(q, *W["correct"]):
        return turn.done(t("correct").format(n=r["correct"], f=r["false_alarm"], u=r["not_rated"],
                                             **_w(r["correct"]), **fmt),
                         "count_correct")
    lc = s["line_crossings"]
    about_alerts = _has(q, "alert", "event", "notification", "message", "அலர்ட்", "நிகழ்வு", "अलर्ट", "इवेंट")
    if (_has(q, *W["came_in"]) and not about_alerts) or _has(q, *W["crossings_total"]) or _has(
            q, "people", "persons", "பேர்", "लोग"):
        if not lc["total"]:
            return turn.done(t("no_crossings").format(**fmt), "count_crossings")
        if _has(q, *W["came_in"]):
            return turn.done(t("came_in").format(i=lc["in"], o=lc["out"], **fmt), "count_came_in")
        return turn.done(t("crossings").format(total=lc["total"], i=lc["in"], o=lc["out"], **fmt), "count_crossings")
    for etype, words in TYPE_WORDS:
        if _has(q, *words):
            row = next((r for r in s["by_type"] if r["type"] == etype), None)
            what = TYPE_NAMES.get(turn.lang, {}).get(etype) or (row["what"] if row else etype.replace("_", " "))
            if not row:
                from backend.app.event_search import label_for
                what = TYPE_NAMES.get(turn.lang, {}).get(etype) or label_for(etype)
                return turn.done(t("type_none").format(what=what, **fmt), "count_type")
            return turn.done(t("type_count").format(n=row["count"], what=what, **_w(row["count"]), **fmt),
                             "count_type")
    key = "total_cam" if cam else "total"
    words = {"ev_w": _w(s["total_events"])["ev_w"], "det_w": _w(s["detections"])["det_w"],
             "notice_w": _w(s["camera_notices"])["notice_w"]}
    return turn.done(t(key).format(total=s["total_events"], det=s["detections"], notices=s["camera_notices"],
                                   camera=cam, **words, **fmt), "count_total")


def _busiest(turn: Turn, q: str) -> dict[str, Any]:
    period, day = _period(q)
    s = turn.tool("period_summary", period=period, day=day)
    if s.get("error"):
        return turn.refuse("dont_know")
    pw = _period_words(turn, s, day)
    b = s["busiest_hour"]
    if not b:
        return turn.done(turn.t("no_detections").format(period=pw).strip().capitalize() if turn.lang == "en"
                         else turn.t("no_detections").format(period=_cap(pw)), "busiest_hour")
    text = turn.t("busiest").format(period=pw if turn.lang == "en" else _cap(pw), frm=b["from"], to=b["to"],
                                    n=b["detections"], **_w(b["detections"]))
    return turn.done(text, "busiest_hour")


def _top_camera(turn: Turn, q: str) -> dict[str, Any]:
    period, day = _period(q)
    s = turn.tool("period_summary", period=period, day=day)
    pw = _period_words(turn, s, day)
    if not s["by_camera"]:
        return turn.done(_cap(turn.t("no_events").format(period=pw)), "top_camera")
    top = s["by_camera"][0]
    return turn.done(_cap(turn.t("top_camera").format(camera=top["camera"], n=top["count"], period=pw)),
                     "top_camera")


def _latest(turn: Turn, q: str) -> dict[str, Any]:
    clip = _has(q, *W["clip"])
    cam = _camera_in(turn.ctx, q)
    res = turn.tool("latest_events", limit=1, kind="detection", with_clip=clip, **({"camera": cam} if cam else {}))
    if not res["events"]:
        return turn.done(turn.t("no_clip" if clip else "no_latest").format(days=res["looked_back_days"]), "latest")
    e = res["events"][0]
    return turn.done(turn.t("latest_clip" if clip else "latest").format(what=turn.what(e), camera=e["camera"],
                                                                        time=e["time"], day=e["day"]), "latest")


def _needs_look(turn: Turn) -> dict[str, Any]:
    res = turn.tool("latest_events", limit=10, kind="detection", unrated_only=True, min_severity="high", days=7)
    if not res["events"]:
        return turn.done(turn.t("needs_none").format(days=res["looked_back_days"]), "needs_look")
    items = [f"{turn.what(e)}, {e['camera']}, {e['day']} {e['time']}" for e in res["events"]]
    return turn.done(turn.t("needs_look").format(n=res["found"], items="; ".join(items), **_w(res["found"])),
                     "needs_look")


def _checks(turn: Turn) -> dict[str, Any]:
    """Bill and gate checks: counts per rule and the owner's marks. Never who, never a verdict."""
    res = turn.tool("bill_gate_checks")
    src = [{"label": "Bill & gate checks", "href": "/checks"}]
    if res.get("error") == "not_allowed":
        return turn.done(turn.t("checks_denied"), "checks")
    if not res.get("listed"):
        return turn.done(turn.t("checks_empty"), "checks", src)
    items = "; ".join(f"{r['label']}: {r['listed']}" for r in res["by_rule"].values())
    if not res["needs_a_look"]:
        return turn.done(turn.t("checks_none").format(items=items), "checks", src)
    n = res["needs_a_look"]
    words = ({"check_w": "check" if n == 1 else "checks", "need": "needs" if n == 1 else "need"})
    return turn.done(turn.t("checks").format(n=n, items=items, **words), "checks", src)


def _search(turn: Turn, question: str) -> dict[str, Any]:
    """Plain-language search: say which filters were used and which words were not, then the latest matches."""
    words = re.sub(r"^\s*(please\s+)?(find|search( for)?|look for|தேடு|खोजो|खोजें|ढूंढो|ढूँढो)\s*", "",
                   question.strip(), flags=re.I) or question
    res = turn.tool("search_events", query=words)
    if res.get("error") == "not_allowed":
        return turn.done(turn.t("search_denied"), "search")
    skipped = turn.t("search_skipped").format(words=", ".join(res["not_understood"])) if res["not_understood"] else ""
    if not res["understood"]:
        return turn.done(turn.t("search_unclear") + skipped, "search")
    filters = "; ".join(res["understood"])
    if not res["total"]:
        return turn.done(turn.t("search_none").format(filters=filters) + skipped, "search", res["sources"][:1])
    items = "; ".join(f"{turn.what(e)}, {e['camera']}, {e['day']} {e['time']}" for e in res["events"][:3])
    n = res["total"]
    return turn.done(turn.t("search_found").format(n=n, event_w="event" if n == 1 else "events", filters=filters,
                                                   items=items) + skipped, "search", res["sources"])


def _channels(turn: Turn, q: str) -> dict[str, Any]:
    t = turn.t
    if _has(q, "whatsapp", "வாட்ஸ்அப்", "व्हाट्सएप"):
        return turn.done(t("whatsapp"), "channels")
    c = turn.tool("alert_channels")
    asked = [k for k, words in (("telegram", ("telegram", "டெலிகிராம்", "टेलीग्राम")),
                                ("email", ("email", "e-mail", "mail", "மின்னஞ்சல்", "ईमेल")),
                                ("web_push", ("browser", "push"))) if _has(q, *words)]
    kinds = asked or ["telegram", "email", "web_push"]
    parts = []
    for kind in kinds:
        name = CHANNEL_NAMES[kind] if turn.lang == "en" or kind != "email" else \
            {"ta": "மின்னஞ்சல்", "hi": "ईमेल"}[turn.lang]
        rows = [r for r in c["channels"] if r["type"] == kind]
        if not rows:
            parts.append(t("chan_missing").format(name=name))
        elif any(r["ready"] for r in rows):
            parts.append(t("chan_ready").format(name=name))
        elif not any(r["enabled"] for r in rows):
            parts.append(t("chan_off").format(name=name))
        else:
            parts.append(t("chan_not_ready").format(name=name, why=rows[0]["why_not"]))
    return turn.done(" ".join(parts), "channels")


def _rules(turn: Turn, q: str) -> dict[str, Any]:
    t = turn.t
    r = turn.tool("rules_overview", days=7)
    rules = r["rules"]
    named = next((x for x in sorted(rules, key=lambda x: len(x["name"]), reverse=True) if x["name"].lower() in q),
                 None)
    if _has(q, *W["false_alarm"]):
        worst = max(rules, key=lambda x: x["rated_false_alarm"], default=None)
        if not worst or not worst["rated_false_alarm"]:
            return turn.done(t("rule_false_none").format(days=r["last_days"]), "rules_false")
        return turn.done(t("rule_false").format(name=worst["name"], f=worst["rated_false_alarm"],
                                                c=worst["rated_correct"], days=r["last_days"]), "rules_false")
    if named and (_has(q, *W["how_many"]) or _has(q, "send", "sent", "அனுப்", "भेज")):
        return turn.done(t("rule_sent").format(name=named["name"], sent=named["messages_sent"],
                                               events=named["events_alerted"], c=named["rated_correct"],
                                               f=named["rated_false_alarm"], u=named["not_rated"],
                                               days=r["last_days"], msg_w=_w(named["messages_sent"])["msg_w"],
                                               ev_w=_w(named["events_alerted"])["ev_w"]), "rule_sent")
    on = r["on"]
    text = t("rules_on").format(names=_join(on)) if on else t("rules_none_on")
    if r["off"] and not _has(q, *W["on"]):
        text += " " + t("rules_off_count").format(n=r["off_count"], **_w(r["off_count"]))
    return turn.done(text, "rules_on")


def _metric(turn: Turn, q: str) -> Optional[dict[str, Any]]:
    for mid, words in METRIC_WORDS:
        if _has(q, *words):
            m = turn.tool("explain_metric", event_type=mid)
            if m.get("error"):
                return None
            return turn.done(turn.t("metric").format(name=m["name"], definition=m["definition"],
                                                     unit=m["counted_in"], source=m["comes_from"],
                                                     status=STATUS_WORDS[turn.lang].get(m["status"], m["status"])),
                             "explain_metric")
    return None


def _event(turn: Turn, event_id: Any) -> dict[str, Any]:
    d = turn.tool("event_detail", event_id=event_id)
    if d.get("error"):
        return turn.refuse("event_missing")
    e, t = d["event"], turn.t
    rating = RATING_WORDS.get(turn.lang, {}).get(e["rating"], e["rating"])
    parts = [t("event").format(what=turn.what(e), camera=e["camera"], time=e["time"], day=e["day"],
                               severity=e["severity"], rating=rating)]
    if d["metric"]:
        parts.append(t("event_meaning").format(definition=d["metric"]["definition"]))
    items = []
    for m in d["alert_messages"]:
        channel = CHANNEL_NAMES.get(m["channel"] or "", m["channel"] or "—")
        rule = m["rule"] or "—"
        if m["status"] == "sent":
            items.append(t("sent_item").format(rule=rule, channel=channel)
                         + (t("sent_secs").format(s=m["seconds_to_send"]) if m["seconds_to_send"] is not None else ""))
        elif m["status"] == "suppressed":
            items.append(t("held_item").format(rule=rule, channel=channel, why=m["held_back_because"]))
        elif m["status"] == "failed":
            items.append(t("failed_item").format(rule=rule, channel=channel))
    parts.append(t("event_sent").format(items="; ".join(items)) if items else t("event_no_msgs"))
    return turn.done(" ".join(parts), "explain_event")


def _setup(turn: Turn) -> dict[str, Any]:
    p = turn.tool("setup_progress")
    steps = turn.t("step")
    if p["all_done"]:
        return turn.done(steps["done"], "setup")
    nxt = p["next_step"]
    return turn.done(steps[nxt["step"]].format(items=_join(nxt["cameras"] or [])), "setup")


def _notices(turn: Turn, q: str) -> dict[str, Any]:
    period, day = _period(q)
    s = turn.tool("period_summary", period=period, day=day)
    pw = _period_words(turn, s, day)
    items = [f"{e['camera']} — {turn.what(e)} ({e['time']})" for e in s["camera_notices_list"]]
    if not items:
        return turn.done(_cap(turn.t("notices_none").format(period=pw)), "camera_notices")
    return turn.done(_cap(turn.t("notices").format(period=pw, items="; ".join(items))), "camera_notices")


# -- router -----------------------------------------------------------------------------------------------------
QUESTION_START = re.compile(r"^(how|what|why|when|where|which|who|is|are|do|does|did|can i|should|was|were)\b")
FUTURE_EN = re.compile(r"\bwill\b.*\b(how many|how much|count|number|be|visit|come|footfall|customers|people|"
                       r"sales|busy|crowd|happen)\b|\b(how many|how much|what|who)\b.*\bwill\b|"
                       r"\bnext (monday|tuesday|wednesday|thursday|friday|saturday|sunday|week|month|year)\b")
FUTURE_HI = re.compile(r"[\u0900-\u097F]*(ेगा|ेगी|ेंगे|ाएगा|ाएगी|ाएंगे|ाएँगे|ोगे)(?![\u0900-\u097F])")
FUTURE_TA = ("வார்கள்", "வருவார்", "நாளைக்கு", "போகிறது", "போகும்")
WHO_START = re.compile(r"^who\b(?! are you)")
PERIOD_WORDS = W["today"] + W["yesterday"] + W["week"]


def _guard(turn: Turn, q: str, qs: str) -> Optional[dict[str, Any]]:
    """Policy refusals, checked in code before any engine or model answers: other shops, identifying people,
    sensitive traits, sales figures, predictions, off-topic, actions, and periods CamTrack has no data for."""
    ctx = turn.ctx
    if _has(q, *W["other_org"]):
        return turn.refuse("other_org")
    if _has(q, *W["identify"]):
        return turn.refuse("identify")
    if _has(q, *W["accuse"]):
        return turn.refuse("accuse")
    if _has(q, *W["sensitive"]):
        return turn.refuse("sensitive")
    if _has(q, *W["business"]):
        return turn.refuse("business")
    if _has(q, *W["future"]) or FUTURE_EN.search(qs) or FUTURE_HI.search(qs) or _has(q, *FUTURE_TA):
        return turn.refuse("future")
    if WHO_START.match(qs):
        return turn.refuse("identify")
    if _has(q, *W["off_topic"]):
        return turn.refuse("off_topic")
    if (ACTION_START.match(qs) and not QUESTION_START.match(qs)) or _has(q, *ACTION_TA, *ACTION_HI):
        rule_words = _has(q, *W["rule"], "alert", "notify", "அலர்ட்", "अलर्ट")
        return turn.refuse("action", page="Rules" if rule_words else "Settings")
    years = [int(y) for y in re.findall(r"\b((?:19|20)\d{2})\b", q)]
    if years:
        start = _data_starts(ctx)
        if min(years) < start.year:
            return turn.refuse("no_data", start=turn.tool("shop_info")["records_start"])
        return turn.refuse("unsupported_period")
    if _has(q, *W["unsupported_period"]):
        return turn.refuse("unsupported_period")
    return None


def identity_check(ctx: Ctx, question: str, lang_hint: Optional[str] = None) -> Optional[dict[str, Any]]:
    """Refuse questions that ask who someone is or about personal traits, before anything else reads them: such a
    question can look like a rule request ("tell me the name of the person at the counter")."""
    lang = detect_lang(question, lang_hint)
    q = " " + re.sub(r"\s+", " ", (question or "").strip().lower()) + " "
    turn = Turn(ctx, lang)
    if _has(q, *W["identify"]) or WHO_START.match(q.strip()):
        return turn.refuse("identify")
    if _has(q, *W["sensitive"]):
        return turn.refuse("sensitive")
    return None


def policy_check(ctx: Ctx, question: str, lang_hint: Optional[str] = None) -> Optional[dict[str, Any]]:
    """The same refusals for a question a model will answer. None when the model may answer."""
    lang = detect_lang(question, lang_hint)
    q = " " + re.sub(r"\s+", " ", (question or "").strip().lower()) + " "
    return _guard(Turn(ctx, lang), q, q.strip())


def answer(ctx: Ctx, question: str, page: Optional[dict[str, Any]] = None, lang_hint: Optional[str] = None
           ) -> dict[str, Any]:
    lang = detect_lang(question, lang_hint)
    turn = Turn(ctx, lang)
    q = " " + re.sub(r"\s+", " ", (question or "").strip().lower()) + " "
    qs = q.strip()
    page = page or {}

    if not qs:
        return turn.done(turn.t("help"), "help")
    # Refusals first: these must never be answered with a number, however they are phrased.
    hit = _guard(turn, q, qs)
    if hit:
        return hit

    # The page the owner is on: "explain this alert" on an open alert.
    if _has(q, *W["this_event"]) or (page.get("event_id") and _has(q, *W["explain"])
                                     and not any(_has(q, *w) for _, w in METRIC_WORDS)):
        if page.get("event_id"):
            return _event(turn, page["event_id"])
        return turn.refuse("needs_event")

    if re.match(r"^(please )?(find|search|look for)\b", qs) or qs.startswith(("தேடு", "खोजो", "खोजें", "ढूंढो", "ढूँढो")):
        return _search(turn, question)
    if _has(q, *W["add_camera"]) or (_has(q, "how") and not _has(q, *W["how_many"]) and _has(q, *W["camera"])
                                     and _has(q, "add", "connect")):
        return turn.done(turn.t("add_camera"), "add_camera", [{"label": "Add camera", "href": "/cameras/new"}])
    if _has(q, *W["next"]):
        return _setup(turn)
    if _has(q, *W["rule"]):
        return _rules(turn, q)
    if _has(q, *W["channel"]) and not _has(q, *W["how_many"]):
        return _channels(turn, q)
    if _has(q, *W["checks"]):
        return _checks(turn)
    if _has(q, *W["needs_look"]):
        return _needs_look(turn)
    if _has(q, *W["explain"]) and not _has(q, *W["how_many"]):
        hit = _metric(turn, q)
        if hit:
            return hit
    if _has(q, *W["camera"]) and _has(q, "most", "busiest", "சிறந்த", "அதிக", "सबसे"):
        return _top_camera(turn, q)
    if _has(q, *W["camera"]) and _has(q, "health check", "picture check", "notice", "அறிவிப்பு", "सूचना"):
        return _notices(turn, q)
    if _has(q, *W["camera"]) and (_has(q, *W["cam_status"]) or _has(q, *W["how_many"])):
        return _cameras(turn, q)
    if _has(q, *W["busiest"]):
        return _busiest(turn, q)
    if _has(q, *W["latest"]) and not _has(q, *W["how_many"]) and (
            _has(q, "alert", "event", "அலர்ட்", "நிகழ்வு", "अलर्ट", "इवेंट", "detection", "detected", "happened",
                 "thing") or _has(q, *W["clip"])):
        return _latest(turn, q)
    if _has(q, *W["clip"]) and not _has(q, *W["how_many"]):
        return _latest(turn, q)
    if _has(q, *W["how_many"]):
        # "How much ..." that names nothing CamTrack counts (money, stock, time) must not get the event total.
        counted = (_has(q, "alert", "event", "detection", "notice", "people", "person", "customer", "visitor",
                        "crossing", "camera", "அலர்ட்", "நிகழ்வு", "अलर्ट", "इवेंट", "लोग", "ग्राहक")
                   or any(_has(q, *words) for _, words in TYPE_WORDS) or _has(q, *W["came_in"])
                   or _has(q, *W["false_alarm"]) or _has(q, *W["correct"]))
        if _has(q, "how much", "எவ்வளவு", "कितना") and not counted:
            return turn.refuse("dont_know")
        return _counts(turn, q)
    names_kind = (any(_has(q, *words) for _, words in TYPE_WORDS) or _has(q, *W["came_in"])
                  or _has(q, *W["crossings_total"]) or _has(q, *W["false_alarm"]))
    if names_kind and (_has(q, *PERIOD_WORDS) or qs.startswith("any ")):
        return _counts(turn, q)
    if _rx(qs, r"^(hi|hello|hey|help|vanakkam|namaste)\b") or _has(q, *W["help"][4:]):
        return turn.done(turn.t("help"), "help")
    return turn.refuse("dont_know")


def rule_names(ctx: Ctx) -> list[str]:
    return [r.name for r in AlertRule.query.filter_by(organization_id=ctx.org_id).all()]
