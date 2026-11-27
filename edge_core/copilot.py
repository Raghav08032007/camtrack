"""Ask Your Shop copilot over event store with EN/TA/HI multilingual support & optional Ollama VLM (no Flask imports)."""

import json
import os
from typing import Any
from urllib import request as urlrequest

# Multilingual intent expansion (English + Tamil/Tanglish + Hindi/Hinglish -> canonical search tokens)
_MULTILINGUAL_ALIASES: dict[str, list[str]] = {
    # Intrusion / Theft
    "திருட்டு": ["intrusion", "theft", "high", "after_hours"],
    "திருடன்": ["intrusion", "theft", "high"],
    "thirattu": ["intrusion", "theft", "high"],
    "உள்ளே": ["intrusion", "line", "entry"],
    "चोरी": ["intrusion", "theft", "high"],
    "चोर": ["intrusion", "theft", "high"],
    "chori": ["intrusion", "theft", "high"],
    "अंदर": ["intrusion", "line", "entry"],
    # Fire / Smoke / Safety
    "தீ": ["fire", "fire_detected", "smoke", "high"],
    "நெருப்பு": ["fire", "fire_detected", "high"],
    "आग": ["fire", "fire_detected", "high"],
    "धुआं": ["smoke", "fire_detected"],
    "aag": ["fire", "fire_detected", "high"],
    "helmet": ["ppe", "safety", "helmet"],
    "ஹெல்மெட்": ["ppe", "safety", "helmet"],
    # Queue / Crowd / Counter
    "கூட்டம்": ["queue", "walkaway", "crowd", "line"],
    "வரிசை": ["queue", "walkaway"],
    "கவுண்டர்": ["queue", "pos", "counter", "cash"],
    "भीड़": ["queue", "walkaway", "crowd", "line"],
    "bheed": ["queue", "walkaway", "crowd"],
    "काउंटर": ["queue", "pos", "counter", "cash"],
    # Time / Summary
    "இன்று": ["today", "summary", "recent"],
    "inniku": ["today", "summary", "recent"],
    "आज": ["today", "summary", "recent"],
    "aaj": ["today", "summary", "recent"],
    "எல்லாம்": ["today", "summary", "all"],
    "सब": ["today", "summary", "all"],
}

_SUMMARY_WORDS = {
    "today", "summary", "all", "happened", "recent", "latest",
    "இன்று", "inniku", "எல்லாம்", "आज", "aaj", "सब",
}


def _detect_language(q: str) -> str:
    if any("\u0b80" <= ch <= "\u0bff" for ch in q) or any(w in q for w in ("inniku", "thirattu")):
        return "ta"
    if any("\u0900" <= ch <= "\u097f" for ch in q) or any(w in q for w in ("aaj", "chori", "bheed", "aag")):
        return "hi"
    return "en"


def answer_shop_question(
    question: str,
    events: list[dict[str, Any]],
    use_ollama: bool = False,
) -> dict[str, Any]:
    """Answer an owner's plain-language question (EN/TA/HI) using verified event-store facts."""
    q = (question or "").strip().lower()
    lang = _detect_language(q)
    if not q:
        return {
            "answer": "Ask a question like 'What happened at the queue?' or 'Show zone alerts'.",
            "matched_events": [],
            "searched_count": len(events),
            "source": "event-store",
            "language": "en",
        }

    raw_tokens = [t for t in q.replace("?", "").replace(".", "").split() if len(t) >= 2]
    tokens: list[str] = []
    for tok in raw_tokens:
        if len(tok) > 2:
            tokens.append(tok)
        if tok in _MULTILINGUAL_ALIASES:
            tokens.extend(_MULTILINGUAL_ALIASES[tok])

    matched: list[dict[str, Any]] = []
    for evt in events:
        haystack = " ".join(
            [
                str(evt.get("summary") or ""),
                str(evt.get("type") or evt.get("event_type") or ""),
                str(evt.get("camera_name") or ""),
                str(evt.get("severity") or ""),
                json.dumps(evt.get("meta_json") or {}),
            ]
        ).lower()
        if any(tok in haystack for tok in tokens):
            matched.append(evt)

    if not matched and any(w in q for w in _SUMMARY_WORDS):
        matched = events[:5]

    severity_rupees = {"high": 450, "medium": 180, "low": 50}
    total_rs = sum(
        int(e.get("estimated_rupee_impact") or severity_rupees.get(str(e.get("severity")), 100))
        for e in matched
        if e.get("feedback") not in ("false_alarm", "down")
    )
    if not matched:
        if lang == "ta":
            deterministic_answer = f"{len(events)} நிகழ்வுகளில் '{question}' க்கு பொருந்தும் நிகழ்வுகள் இல்லை."
        elif lang == "hi":
            deterministic_answer = f"{len(events)} घटनाओं में '{question}' से मेल खाने वाली कोई घटना नहीं मिली।"
        else:
            deterministic_answer = (
                f"Searched {len(events)} recent event(s). No events matched '{question}'. "
                "Try asking about 'intrusion', 'line', 'high', or 'today'."
            )
    else:
        top = matched[0]
        top_desc = top.get("summary") or f"{top.get('type', 'event')} ({top.get('severity', 'medium')}) on {top.get('camera_name') or 'camera'}"
        if lang == "ta":
            deterministic_answer = f"{len(events)} நிகழ்வுகளில் {len(matched)} பொருந்தியது (மதிப்பு ₹{total_rs}). சமீபத்தியது: {top_desc}."
        elif lang == "hi":
            deterministic_answer = f"{len(events)} में से {len(matched)} घटनाएं मिलीं (अनुमानित ₹{total_rs}). नवीनतम: {top_desc}."
        else:
            deterministic_answer = (
                f"Found {len(matched)} matching event(s) out of {len(events)} checked "
                f"(est. ₹{total_rs} impact). Latest: {top_desc}."
            )

    source = "event-store"
    final_answer = deterministic_answer

    if use_ollama and matched:
        ollama_url = os.getenv("OLLAMA_URL", "http://localhost:11434/api/generate")
        ollama_model = os.getenv("OLLAMA_MODEL", "llama3.2")
        facts = "\n".join(f"- {e.get('created_at')}: {e.get('summary')} (₹{e.get('estimated_rupee_impact')})" for e in matched[:5])
        prompt = (
            f"Answer the shop owner's question concisely using ONLY these verified camera events:\n"
            f"{facts}\nQuestion: {question}"
        )
        try:
            body = json.dumps({"model": ollama_model, "prompt": prompt, "stream": False}).encode("utf-8")
            req = urlrequest.Request(ollama_url, data=body, headers={"Content-Type": "application/json"}, method="POST")
            with urlrequest.urlopen(req, timeout=2.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if data.get("response"):
                    final_answer = data["response"].strip()
                    source = "ollama+event-store"
        except Exception:
            pass

    return {
        "answer": final_answer,
        "matched_events": matched[:6],
        "searched_count": len(events),
        "source": source,
        "language": lang,
    }
