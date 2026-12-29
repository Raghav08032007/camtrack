"""Phase 6: one assistant turn, whatever the provider.

1. Pick the provider: the server's ASSISTANT_PROVIDER (offline | local | claude). Cloud runs only if the
   organisation has opted in to cloud AI; otherwise, or when a model is unreachable, the built-in engine answers and
   the reply says so.
2. Run it. The provider calls tools; every call and its full result is kept for this turn.
3. Grounding check: any number in the reply that no tool returned withholds the reply (audit-logged).
4. Return the reply with the pages its numbers come from.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from flask import current_app

from backend.app.assistant import engine, rule_draft, rule_parse
from backend.app.assistant.grounding import unverified_numbers
from backend.app.assistant.providers import CloudClaude, LocalModel, ProviderError
from backend.app.assistant.tools import Ctx
from backend.app.extensions import db
from backend.app.models import AuditLog

WITHHELD = {
    "en": "I worked out an answer but couldn't check one of its numbers against your CamTrack data, so I'm not "
          "showing it. Try asking in a simpler way, or open the Reports page.",
    "ta": "ஒரு பதில் கிடைத்தது, ஆனால் அதில் உள்ள ஒரு எண்ணை உங்கள் CamTrack தரவுடன் சரிபார்க்க முடியவில்லை, அதனால் "
          "காட்டவில்லை. எளிமையாகக் கேட்டுப் பாருங்கள், அல்லது Reports பக்கத்தைத் திறக்கவும்.",
    "hi": "जवाब तो बना, पर उसकी एक संख्या आपके CamTrack डेटा से मेल नहीं खाई, इसलिए मैं उसे नहीं दिखा रहा। सीधे "
          "शब्दों में पूछें, या Reports पेज खोलें।",
}
MODEL_REFUSED = {
    "en": "I can't help with that one. Ask me about your cameras, events, alerts or rules.",
    "ta": "இதற்கு என்னால் உதவ முடியாது. உங்கள் கேமரா, நிகழ்வுகள், அலர்ட், விதிகள் பற்றிக் கேளுங்கள்.",
    "hi": "इसमें मैं मदद नहीं कर सकता। अपने कैमरों, इवेंट, अलर्ट या नियमों के बारे में पूछें।",
}


def audit(org_id: int, user_id: Optional[int], action: str, detail: str) -> None:
    db.session.add(AuditLog(organization_id=org_id, user_id=user_id, action=action, detail=detail[:255]))
    db.session.commit()


def provider_status(ctx: Ctx) -> dict[str, Any]:
    cfg = current_app.config
    configured = str(cfg.get("ASSISTANT_PROVIDER") or "offline").lower()
    opted_in = bool(ctx.org and ctx.org.cloud_ai_opt_in)
    active, note = "offline", None
    if configured == "claude":
        if not opted_in:
            note = "cloud_not_opted_in"
        else:
            active = "claude"
    elif configured in ("local", "hybrid"):
        if not cfg.get("ASSISTANT_LOCAL_MODEL"):
            note = "local_model_not_set"
        else:
            active = configured
    return {"configured": configured, "active": active, "note": note, "cloud_ai_opt_in": opted_in,
            "model": {"claude": cfg.get("ASSISTANT_CLAUDE_MODEL"), "local": cfg.get("ASSISTANT_LOCAL_MODEL"),
                      "hybrid": f"built-in + {cfg.get('ASSISTANT_LOCAL_MODEL')}", "offline": "built-in"}[active],
            "frames_leave_site": False}


def _provider(ctx: Ctx, name: str):
    cfg = current_app.config
    steps = int(cfg.get("ASSISTANT_MAX_TOOL_STEPS", 6))
    if name == "claude":
        return CloudClaude(model=cfg["ASSISTANT_CLAUDE_MODEL"], effort=cfg.get("ASSISTANT_CLAUDE_EFFORT", "medium"),
                           fallbacks=cfg.get("ASSISTANT_CLAUDE_FALLBACKS", "default"), max_steps=steps,
                           client=current_app.extensions.get("assistant_claude_client"),
                           audit=lambda action, detail: audit(ctx.org_id, ctx.user_id, action, detail))
    return LocalModel(url=cfg.get("ASSISTANT_LOCAL_URL", "http://127.0.0.1:11434"), model=cfg["ASSISTANT_LOCAL_MODEL"],
                      max_steps=steps, post=current_app.extensions.get("assistant_local_post"),
                      timeout=float(cfg.get("ASSISTANT_LOCAL_TIMEOUT", 120)),
                      think=bool(cfg.get("ASSISTANT_LOCAL_THINK", False)))


def _sources(calls: list[dict[str, Any]], extra: list[dict[str, str]]) -> list[dict[str, str]]:
    seen, out = set(), []
    for src in [s for c in calls for s in (c["result"].get("sources") or [])] + list(extra or []):
        if src.get("href") and src["href"] not in seen:
            seen.add(src["href"])
            out.append({"label": src.get("label") or src["href"], "href": src["href"]})
    return out[:6]


def draft_mode(ctx: Ctx) -> str:
    """How rule requests are read: the built-in parser, the local model, or both. The cloud provider does not
    draft rules (Phase 7 uses the built-in parser for it)."""
    active = provider_status(ctx)["active"]
    return active if active in ("local", "hybrid") else "offline"


def _rule_reply(ctx: Ctx, question: str, lang: str) -> dict[str, Any]:
    d = rule_draft.draft(ctx, question, lang, draft_mode(ctx))
    refused = d["action"] == "refuse"
    if refused:
        audit(ctx.org_id, ctx.user_id, "assistant_rule_refused", f"{d.get('reason')}: {question[:200]}")
    return {"answer": d.get("lead") or "", "refused": refused, "reason": d.get("reason") if refused else None,
            "intent": "rule_draft", "lang": lang, "provider": d["source"], "provider_note": None,
            "sources": [{"label": "Rules", "href": "/rules"}], "tools_used": [], "unverified_numbers": [],
            "draft": {k: v for k, v in d.items() if k != "spec"}}


# Phase 8: "what should I set up?" goes to the business advisor. "What should I do next?" stays with the engine's
# setup steps.
ADVICE = re.compile(r"\b(suggest\w*|recommend\w*|advice|advise|improve|ideas?)\b|what should i (set ?up|watch|track|"
                    r"measure|monitor|add|change)|what (rules|features|metrics) should|பரிந்துரை|ஆலோசனை|सुझाव|सलाह")
ADVICE_LEAD = {
    "en": "Here is what I suggest for your shop, from your last {days} days of CamTrack data and your setup answers:",
    "ta": "உங்கள் கடைக்கான பரிந்துரைகள் (கடந்த {days} நாள் CamTrack தரவு மற்றும் உங்கள் பதில்களிலிருந்து):",
    "hi": "आपकी दुकान के लिए मेरे सुझाव (पिछले {days} दिन के CamTrack डेटा और आपके जवाबों से):",
}
ADVICE_NONE = {
    "en": "I have no suggestions right now: your setup covers what your data shows. Check again after a few days.",
    "ta": "இப்போது பரிந்துரை எதுவும் இல்லை. சில நாட்கள் கழித்து மீண்டும் பாருங்கள்.",
    "hi": "अभी कोई सुझाव नहीं है। कुछ दिन बाद फिर देखें।",
}
ADVICE_MORE = {"en": "All suggestions, with the numbers behind each, are on the Suggestions page.",
               "ta": "எல்லாப் பரிந்துரைகளும் அவற்றின் எண்களும் Suggestions பக்கத்தில் உள்ளன.",
               "hi": "सभी सुझाव और उनके पीछे के आँकड़े Suggestions पेज पर हैं।"}


def _advice_reply(ctx: Ctx, question: str, lang: str) -> dict[str, Any]:
    from backend.app import advisor

    res = advisor.suggest(ctx.org_id, now=ctx.now)
    top = res["suggestions"][:3]
    if top:
        lines = [ADVICE_LEAD[lang].format(days=res["days"])]
        lines += [f"- {s['title']}: {s['text']}" for s in top]
        lines.append(ADVICE_MORE[lang])
        answer = "\n".join(lines)
    else:
        answer = ADVICE_NONE[lang]
    # Checked against the evidence and the names only, not against the advisor's own sentences.
    checked = {"days": res["days"], "evidence": [e for s in top for e in s["evidence"]],
               "names": [s["subject"] for s in top] + [n for s in top for n in re.findall(r"“([^”]*)”", s["text"])]}
    bad = unverified_numbers(answer, [checked], question)
    if bad:
        audit(ctx.org_id, ctx.user_id, "assistant_answer_withheld", f"provider=advisor unverified={','.join(bad[:8])}")
        return {"answer": WITHHELD[lang], "refused": True, "reason": "unverified_number", "intent": "advice",
                "lang": lang, "provider": "offline", "provider_note": None, "sources": [], "tools_used": [],
                "unverified_numbers": bad}
    sources = [{"label": "Suggestions", "href": "/suggestions"}]
    sources += [{"label": e["label"], "href": e["href"]} for s in top for e in s["evidence"] if e.get("href")]
    return {"answer": answer, "refused": False, "reason": None, "intent": "advice", "lang": lang,
            "provider": "offline", "provider_note": None, "sources": _sources([], sources),
            "tools_used": [{"name": "advisor_suggestions", "args": {"days": res["days"]}}],
            "unverified_numbers": [], "suggestions": top}


def _refusal_reply(result: dict[str, Any], lang: str) -> dict[str, Any]:
    """A refusal from the built-in checks, in the same shape as every other chat reply."""
    return {"answer": result["answer"], "refused": True, "reason": result.get("reason"),
            "intent": result.get("intent"), "lang": lang, "provider": "offline", "provider_note": None,
            "sources": [], "tools_used": [], "unverified_numbers": []}


def chat(ctx: Ctx, question: str, page: Optional[dict[str, Any]] = None, lang_hint: Optional[str] = None,
         history: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    question = (question or "").strip()[:500]
    lang = engine.detect_lang(question, lang_hint)
    ident = engine.identity_check(ctx, question, lang_hint)
    if ident:
        return _refusal_reply(ident, lang)
    # Phase 7: requests to watch for something, or to change a rule, become a draft the owner confirms. Drafts
    # hold rule settings, not facts about the shop, so they skip the number check; nothing is saved here.
    # Phase 8: a request for advice that names nothing to watch goes to the advisor, even when it is phrased like
    # an instruction ("tell me your suggestions"); one that names something to watch is a rule request.
    advice = bool(ADVICE.search(question.lower())) and not rule_parse.parse(question)["kinds"]
    if not advice and (rule_parse.is_rule_request(question) or rule_parse.NEW_PEOPLE.search(question.lower())):
        return _rule_reply(ctx, question, lang)
    if advice and rule_parse.NEW_PEOPLE.search(question.lower()):
        return _rule_reply(ctx, question, lang)
    if advice:
        guard = engine.policy_check(ctx, question, lang_hint)
        if guard:
            return _refusal_reply(guard, lang)
        return _advice_reply(ctx, question, lang)
    status = provider_status(ctx)
    used, note = status["active"], status["note"]
    result: Optional[dict[str, Any]] = None
    fallback: Optional[dict[str, Any]] = None
    if used == "hybrid":
        # The built-in engine answers what it recognises (instant, exact); the local model gets the rest.
        result = engine.answer(ctx, question, page, lang_hint)
        if result.get("reason") == "dont_know":
            fallback, result = result, None
            used = "local"
        else:
            used = "offline"
    if used in ("local", "claude") and result is None:
        # Policy refusals are enforced in code, never left to a model.
        result = engine.policy_check(ctx, question, lang_hint)
        if result is None:
            try:
                result = _provider(ctx, used).run(ctx, question, page, history)
            except ProviderError as exc:
                note = f"{used}_unavailable"
                audit(ctx.org_id, ctx.user_id, "assistant_provider_fallback", f"{used}: {exc}")
                used = "offline"
                result = fallback if status["active"] == "hybrid" else None
        else:
            used = "offline"
    if result is None:
        result = engine.answer(ctx, question, page, lang_hint)
    if result.get("reason") == "model_refused":
        result["answer"] = MODEL_REFUSED[lang]
    calls = result.get("calls") or []
    bad = unverified_numbers(result["answer"], [c["result"] for c in calls], question)
    withheld = bool(bad)
    if withheld:
        audit(ctx.org_id, ctx.user_id, "assistant_answer_withheld",
              f"provider={used} unverified={','.join(bad[:8])} tools={','.join(c['name'] for c in calls)}")
        result = {**result, "answer": WITHHELD[lang], "refused": True, "reason": "unverified_number"}
    if not result["answer"]:
        result = {**result, "answer": engine.T[lang]["refuse"]["dont_know"], "refused": True,
                  "reason": result.get("reason") or "empty"}
    return {
        "answer": result["answer"], "refused": bool(result.get("refused")), "reason": result.get("reason"),
        "intent": result.get("intent"), "lang": lang, "provider": used, "provider_note": note,
        "sources": [] if withheld else _sources(calls, result.get("extra_sources") or []),
        "tools_used": [{"name": c["name"], "args": c["args"]} for c in calls],
        "unverified_numbers": bad,
    }
