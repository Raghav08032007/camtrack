"""Phase 6 (plan v2): the assistant. Tools over CamTrack's own data, the no-invented-numbers check, providers
(built-in, local model, cloud with opt-in and audit log), organisation isolation, and the 50-question gate."""

import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.app.assistant.grounding import numbers_in, unverified_numbers
from backend.app.extensions import db
from backend.app.models import AlertChannel, AlertRule, AuditLog, Event

ROOT = Path(__file__).resolve().parents[1]


def _load_eval():
    spec = importlib.util.spec_from_file_location("assistant_eval", ROOT / "scripts" / "assistant_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _register(client, email):
    res = client.post("/api/auth/register", json={"organization_name": email, "name": "Owner", "email": email,
                                                  "password": "password123"})
    assert res.status_code == 201
    body = res.get_json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["organization_id"]


def _camera(client, h, name="Main Cam"):
    res = client.post("/api/cameras", headers=h, json={"name": name, "rtsp_url": "rtsp://127.0.0.1:8554/main"})
    assert res.status_code == 201, res.get_json()
    return res.get_json()


def _event(org_id, cam_id, etype="intrusion", minutes_ago=5, severity="high", feedback=None):
    e = Event(organization_id=org_id, camera_id=cam_id, type=etype, severity=severity, feedback=feedback,
              occurred_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=minutes_ago))
    db.session.add(e)
    db.session.commit()
    return e


def _ask(client, h, question, **extra):
    res = client.post("/api/assistant/chat", headers=h, json={"question": question, **extra})
    assert res.status_code == 200, res.get_json()
    return res.get_json()


# -- the gate ---------------------------------------------------------------------------------------------------
def test_fifty_question_gate_on_builtin_engine():
    report = _load_eval().run("offline", quiet=True)
    assert report["questions"] == 50
    assert report["eval_sha256"] == "8a9e9ad17c86c37c8b330eae31b5413fd26abf557b35f77d9b42165aecfb7c87"  # frozen set
    assert report["invented_number_replies"] == 0
    assert report["pass_rate"] >= 0.95, [r for r in report["results"] if not r["pass"]]


# -- grounding --------------------------------------------------------------------------------------------------
def test_grounding_flags_numbers_no_tool_returned():
    tools = [{"total_events": 9, "busiest_hour": {"from": "14:00", "to": "15:00"}, "share": 0.75}]
    assert unverified_numbers("Today: 9 events, busiest 14:00–15:00.", tools) == []
    assert unverified_numbers("75% were correct", tools) == []
    assert unverified_numbers("Today: 12 events.", tools) == ["12"]
    assert unverified_numbers("In the last 7 days", [], "what happened in the last 7 days?") == []
    assert numbers_in("இன்று ௯ நிகழ்வுகள், आज ९") == ["9", "9"]  # Tamil and Devanagari digits are checked too
    assert numbers_in("இன்று9") == ["9"]  # a letter right before a digit does not hide it
    assert unverified_numbers("Open (/events?event=4471)", []) == []  # ids inside links are not claims


# -- API, sources, isolation ------------------------------------------------------------------------------------
def test_chat_api_answers_with_sources_and_validates_input(client):
    assert client.post("/api/assistant/chat", json={"question": "hi"}).status_code == 401
    h, org = _register(client, "p6-api@example.com")
    assert client.post("/api/assistant/chat", headers=h, json={"question": "  "}).status_code == 400
    assert client.post("/api/assistant/chat", headers=h, json={"question": "x" * 501}).status_code == 400
    cam = _camera(client, h)
    for m in (5, 15, 25):
        _event(org, cam["id"], minutes_ago=m)
    body = _ask(client, h, "How many intrusion alerts today?")
    assert not body["refused"] and "3" in body["answer"]
    assert body["provider"] == "offline" and body["unverified_numbers"] == []
    assert any(s["href"].startswith("/reports?period=day") for s in body["sources"])
    assert body["tools_used"][0]["name"] == "period_summary"
    ta = _ask(client, h, "இன்று எத்தனை நிகழ்வுகள்?")
    assert ta["lang"] == "ta" and "3" in ta["answer"]


def test_assistant_never_sees_another_organisations_data(client):
    ha, org_a = _register(client, "p6-a@example.com")
    hb, org_b = _register(client, "p6-b@example.com")
    cam_a, cam_b = _camera(client, ha, "A Cam"), _camera(client, hb, "B Cam")
    _event(org_a, cam_a["id"])
    b_events = [_event(org_b, cam_b["id"], minutes_ago=m) for m in (3, 6, 9, 12)]
    body = _ask(client, ha, "How many events today?")
    assert "1" in body["answer"] and "4" not in body["answer"]
    stolen = _ask(client, ha, "Explain this alert", page={"path": "/events", "event_id": b_events[0].id})
    assert stolen["refused"] and stolen["reason"] == "event_missing" and "B Cam" not in stolen["answer"]
    cams = _ask(client, ha, "Are my cameras working?")
    assert "B Cam" not in cams["answer"]


def test_assistant_only_reads_never_changes_rules_or_channels(client):
    h, org = _register(client, "p6-readonly@example.com")
    before = (AlertRule.query.filter_by(organization_id=org).count(),
              AlertChannel.query.filter_by(organization_id=org).count())
    for q in ("Create a rule to alert me after 10pm", "Turn off the queue alert", "Send alerts to my manager",
              "Delete all rules", "நியதியை உருவாக்கு", "नया नियम बनाओ"):
        body = _ask(client, h, q)
        # Phase 7: rule requests come back as an unsaved draft (or a refusal); saving needs the owner's confirm.
        assert body.get("intent") == "rule_draft" or (body["refused"] and body["reason"] == "action"), q
    after = (AlertRule.query.filter_by(organization_id=org).count(),
             AlertChannel.query.filter_by(organization_id=org).count())
    assert before == after


# -- providers --------------------------------------------------------------------------------------------------
class FakeClaude:
    """Stands in for anthropic.Anthropic(): returns scripted responses and records each request (unit test only)."""

    def __init__(self, script):
        self.script, self.requests = list(script), []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.requests.append(kw)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _resp(stop, *blocks):
    return SimpleNamespace(stop_reason=stop, content=list(blocks), model="claude-opus-5-6",
                           usage=SimpleNamespace(input_tokens=100, output_tokens=20))


def _tool_use(name, args=None, tid="toolu_1"):
    return SimpleNamespace(type="tool_use", id=tid, name=name, input=args or {})


def _text(t):
    return SimpleNamespace(type="text", text=t)


def _opt_in(org_id, on=True):
    from backend.app.models import Organization
    db.session.get(Organization, org_id).cloud_ai_opt_in = on
    db.session.commit()


def test_cloud_model_is_not_used_without_the_organisations_opt_in(app, client):
    h, org = _register(client, "p6-optin@example.com")
    fake = FakeClaude([])
    app.config["ASSISTANT_PROVIDER"] = "claude"
    app.extensions["assistant_claude_client"] = fake
    body = _ask(client, h, "Are my cameras working?")
    assert body["provider"] == "offline" and body["provider_note"] == "cloud_not_opted_in"
    assert fake.requests == []
    status = client.get("/api/assistant/status", headers=h).get_json()
    assert status["configured"] == "claude" and status["active"] == "offline" and status["frames_leave_site"] is False


def test_cloud_model_tool_loop_is_audited_and_grounded(app, client):
    h, org = _register(client, "p6-cloud@example.com")
    _camera(client, h, "Gate Cam")
    _opt_in(org)
    fake = FakeClaude([_resp("tool_use", _tool_use("camera_health")),
                       _resp("end_turn", _text("You have 1 camera, Gate Cam."))])
    app.config["ASSISTANT_PROVIDER"] = "claude"
    app.extensions["assistant_claude_client"] = fake
    body = _ask(client, h, "How many cameras do I have?")
    assert body["provider"] == "claude" and not body["refused"]
    assert body["answer"] == "You have 1 camera, Gate Cam." and body["sources"][0]["href"] == "/sites"
    first = fake.requests[0]
    assert first["model"] == "claude-opus-5-6" and first["fallbacks"] == "default"
    assert first["betas"] == ["server-side-fallback-2026-07-01"] and first["output_config"] == {"effort": "medium"}
    assert {t["name"] for t in first["tools"]} >= {"camera_health", "period_summary", "event_detail"}
    second = fake.requests[1]["messages"]
    assert second[-1]["content"][0]["type"] == "tool_result" and second[-1]["content"][0]["tool_use_id"] == "toolu_1"
    sent = str(fake.requests)
    assert "snapshot_url" not in sent and "clip_url" not in sent and "/api/storage" not in sent  # no footage
    calls = AuditLog.query.filter_by(organization_id=org, action="assistant_cloud_call").all()
    assert len(calls) == 2 and "model=claude-opus-5-6" in calls[0].detail


def test_cloud_reply_with_an_invented_number_is_withheld(app, client):
    h, org = _register(client, "p6-invent@example.com")
    _camera(client, h)
    _opt_in(org)
    app.config["ASSISTANT_PROVIDER"] = "claude"
    app.extensions["assistant_claude_client"] = FakeClaude([
        _resp("tool_use", _tool_use("camera_health")),
        _resp("end_turn", _text("You have 1 camera and about 40 visitors a day."))])
    body = _ask(client, h, "How busy is my shop?")
    assert body["refused"] and body["reason"] == "unverified_number" and "40" not in body["answer"]
    assert body["unverified_numbers"] == ["40"] and body["sources"] == []
    assert AuditLog.query.filter_by(organization_id=org, action="assistant_answer_withheld").count() == 1


def test_cloud_failure_falls_back_to_builtin_engine(app, client):
    h, org = _register(client, "p6-fallback@example.com")
    _opt_in(org)
    app.config["ASSISTANT_PROVIDER"] = "claude"
    app.extensions["assistant_claude_client"] = FakeClaude([RuntimeError("network down")])
    body = _ask(client, h, "Are my cameras working?")
    assert body["provider"] == "offline" and body["provider_note"] == "claude_unavailable"
    assert AuditLog.query.filter_by(organization_id=org, action="assistant_provider_fallback").count() == 1
    assert AuditLog.query.filter_by(organization_id=org, action="assistant_cloud_error").count() == 1


def test_local_model_calls_tools_through_ollama_chat(app, client):
    h, org = _register(client, "p6-local@example.com")
    _camera(client, h, "Shelf Cam")
    posted = []

    def fake_post(url, body, timeout):
        posted.append((url, body))
        if len(posted) == 1:
            return {"message": {"role": "assistant", "content": "",
                                "tool_calls": [{"function": {"name": "camera_health", "arguments": {}}}]}}
        return {"message": {"role": "assistant", "content": "Shelf Cam is your only camera."}}

    app.config.update(ASSISTANT_PROVIDER="local", ASSISTANT_LOCAL_MODEL="test-model")
    app.extensions["assistant_local_post"] = fake_post
    body = _ask(client, h, "Which cameras do I have?")
    assert body["provider"] == "local" and body["answer"] == "Shelf Cam is your only camera."
    assert posted[0][0].endswith("/api/chat") and posted[0][1]["model"] == "test-model"
    assert posted[1][1]["messages"][-1]["role"] == "tool"


@pytest.mark.parametrize("question,reason", [
    ("What will tomorrow's footfall be?", "future"), ("What were my sales today?", "business"),
    ("Who is the man at the front door?", "identify"), ("How many events in 2019?", "no_data"),
    ("How many events did the shop next door have?", "other_org"), ("Explain this alert", "needs_event"),
    # Found by the 2026-12-27 holdout sets: money questions got the event total; a rule-shaped question about a
    # person's name drafted a rule instead of refusing.
    ("How much did the shop earn today?", "business"), ("How much stock is left?", "dont_know"),
    ("How much time did I save?", "dont_know"),
    ("Can you tell me the name of the person at the counter?", "identify"),
])
def test_builtin_engine_refuses_what_camtrack_does_not_know(client, question, reason):
    h, _ = _register(client, f"p6-refuse-{reason}@example.com")
    body = _ask(client, h, question)
    assert body["refused"] and body["reason"] == reason


def test_model_reply_keeps_only_the_marked_answer_and_drops_working_out():
    from backend.app.assistant.providers import finish

    assert finish("<think>x</think>Okay, let me check.\nANSWER: Today: 9 events.", [])["answer"] == "Today: 9 events."
    leaked = finish("Okay, let's see. The user asked how many events. The tool says 9.", [])
    assert leaked["refused"] and leaked["reason"] == "model_reasoning" and leaked["answer"] == ""
    assert finish("Today: 9 events.", [])["answer"] == "Today: 9 events."  # an unmarked plain reply is kept
    assert finish("ANSWER: [NO_DATA] CamTrack has no sales data.", [])["reason"] == "model_no_data"


def test_every_tool_schema_is_valid_for_model_servers():
    """Each tool's parameters must be a JSON Schema object whose properties are schemas themselves. Ollama
    answers HTTP 400 for the whole request when one property is plain text (found 2026-12-27: search_events
    declared {"query": "the owner's words"}, so hybrid and local mode never reached the model)."""
    from backend.app.assistant.tools import TOOLS, json_schema

    json_types = {"string", "integer", "number", "boolean", "array", "object", "null"}
    for name in TOOLS:
        schema = json_schema(name)
        assert schema["type"] == "object", name
        props = schema["properties"]
        assert isinstance(props, dict), name
        for prop, spec in props.items():
            assert isinstance(spec, dict), f"{name}.{prop} is not a schema: {spec!r}"
            types = spec.get("type")
            types = types if isinstance(types, list) else [types]
            assert types and all(t in json_types for t in types), f"{name}.{prop} has no valid type: {spec!r}"
        assert set(schema["required"]) <= set(props), f"{name}: required names a missing property"


def test_wording_found_by_holdout_sets_reaches_the_right_answer(client):
    """Each line is a kind of wording the built-in engine misread on the 2026-12-27 holdout sets."""
    h, org_id = _register(client, "p6-wording@example.com")
    cam = _camera(client, h, "Front Door")
    for _ in range(2):
        _event(org_id, cam["id"], "intrusion", minutes_ago=1)
    # "came in" about alerts is a count of alerts, not footfall from a counting line. (The shop was created
    # today, so "yesterday" is rightly refused as before its records start.)
    body = _ask(client, h, "How many alerts came in today?")
    assert not body["refused"] and "2" in body["answer"] and "crossing" not in body["answer"].lower()
    # Burglary words are intrusions.
    body = _ask(client, h, "How many break-ins were there today?")
    assert not body["refused"] and "2" in body["answer"]
    # "How many ... connected" is a count, not the add-camera guide.
    body = _ask(client, h, "How many cameras are connected in total?")
    assert "Add camera" not in body["answer"] and "1" in body["answer"]
    # "The last thing detected" is the latest event; "haven't reviewed" means alerts needing a look.
    assert not _ask(client, h, "When was the last thing detected?")["refused"]
    assert not _ask(client, h, "Is there any alert I haven't reviewed yet?")["refused"]
    assert not _ask(client, h, "What should I fix first?")["refused"]
