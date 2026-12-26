"""Phase 6: the CamTrack assistant (chat panel on every page). Answers only through read-only tools over CamTrack's
own data, shows where every number comes from, and withholds any reply with a number it cannot check."""

from __future__ import annotations

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required

from backend.app.assistant import rule_draft
from backend.app.assistant.service import chat, draft_mode, provider_status
from backend.app.assistant.tools import Ctx

assistant_bp = Blueprint("assistant", __name__, url_prefix="/api/assistant")


def _ctx() -> Ctx:
    try:
        user_id = int(get_jwt_identity())
    except (TypeError, ValueError):
        user_id = None
    return Ctx(org_id=int(get_jwt()["org_id"]), user_id=user_id)


@assistant_bp.get("/status")
@jwt_required()
def status():
    return jsonify(provider_status(_ctx()))


@assistant_bp.post("/chat")
@jwt_required()
def post_chat():
    p = request.get_json(silent=True) or {}
    question = str(p.get("question") or "").strip()
    if not question:
        return jsonify({"error": "Ask a question"}), 400
    if len(question) > 500:
        return jsonify({"error": "Keep the question under 500 characters"}), 400
    page = p.get("page") if isinstance(p.get("page"), dict) else {}
    page = {"path": str(page.get("path") or "")[:120],
            "event_id": page.get("event_id") if isinstance(page.get("event_id"), int) else None}
    history = p.get("history") if isinstance(p.get("history"), list) else []
    lang = p.get("lang") if p.get("lang") in ("en", "ta", "hi") else None
    return jsonify(chat(_ctx(), question, page, lang, history))


@assistant_bp.post("/rule-draft")
@jwt_required()
def post_rule_draft():
    """Draft a rule from the owner's words. Read-only: nothing is saved."""
    p = request.get_json(silent=True) or {}
    text = str(p.get("text") or "").strip()
    if not text or len(text) > 500:
        return jsonify({"error": "Describe what to watch for (up to 500 characters)"}), 400
    lang = p.get("lang") if p.get("lang") in ("en", "ta", "hi") else "en"
    ctx = _ctx()
    return jsonify({"draft": _public(rule_draft.draft(ctx, text, lang, draft_mode(ctx)))})


@assistant_bp.post("/rule-draft/confirm")
@jwt_required()
def post_rule_confirm():
    """Save a draft the owner (or a manager) confirmed. Every change is recorded and can be undone."""
    if str(get_jwt().get("role") or "owner") not in ("owner", "manager"):
        return jsonify({"error": "Only the owner or a manager can save rules. Ask them to confirm it."}), 403
    ctx = _ctx()
    result, err = rule_draft.confirm(ctx, ctx.user_id, request.get_json(silent=True) or {})
    if err:
        from backend.app.extensions import db

        db.session.rollback()
        return jsonify({"error": err}), 400
    return jsonify(result), 201


def _public(d: dict) -> dict:
    """The draft as the app shows it (the parsed request stays on the server, apart from its source)."""
    return {k: v for k, v in d.items() if k != "spec"}
