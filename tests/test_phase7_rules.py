"""Phase 7 (plan v2): rules from plain words. The 30-request gate with the notification audit, drafts that change
nothing until the owner confirms, zones drawn while confirming, undo for every change, organisation isolation,
opening hours, each rule's metric against its baseline, the daily summary per rule, and the local-model path."""

import importlib.util
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.app.extensions import db
from backend.app.models import AlertDelivery, AlertRule, AuditLog, Event, RuleChange, User, Zone

ROOT = Path(__file__).resolve().parents[1]
GATE_SHA = "4e550e06563e79801503ade552681ce2dbfcc412ed8f9defbe990c16e1ff6dfc"
NIGHT_RULE = "Tell me if anyone enters the store room at night"


def _load_eval():
    spec = importlib.util.spec_from_file_location("rule_eval", ROOT / "scripts" / "rule_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _register(client, email):
    res = client.post("/api/auth/register", json={"organization_name": email, "name": "Owner", "email": email,
                                                  "password": "password123"})
    assert res.status_code == 201
    body = res.get_json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["organization_id"]


def _shop(client, email):
    """An owner with one camera and a 'Store room' zone on it."""
    h, org = _register(client, email)
    res = client.post("/api/cameras", headers=h, json={"name": "Back Store", "rtsp_url": "rtsp://127.0.0.1:8554/b"})
    assert res.status_code == 201, res.get_json()
    cam = res.get_json()
    zone = Zone(organization_id=org, camera_id=cam["id"], name="Store room", type="intrusion",
                polygon_json=[{"x": 0.1, "y": 0.1}, {"x": 0.9, "y": 0.1}, {"x": 0.9, "y": 0.9}])
    db.session.add(zone)
    db.session.commit()
    return h, org, cam, zone


def _token_for(app, org, role, email):
    from flask_jwt_extended import create_access_token

    user = User(organization_id=org, email=email, name=role.title(), password_hash="x", role=role)
    db.session.add(user)
    db.session.commit()
    token = create_access_token(identity=str(user.id), additional_claims={"org_id": org, "role": role})
    return {"Authorization": f"Bearer {token}"}


def _draft(client, h, text, **extra):
    res = client.post("/api/assistant/rule-draft", headers=h, json={"text": text, **extra})
    assert res.status_code == 200, res.get_json()
    return res.get_json()["draft"]


def _rule_rows():
    return [json.dumps(r.to_dict(), sort_keys=True, default=str) for r in AlertRule.query.order_by(AlertRule.id)]


# -- the gate ---------------------------------------------------------------------------------------------------
def test_thirty_request_gate_with_notification_audit():
    report = _load_eval().run("offline", quiet=True)
    assert report["eval_sha256"] == GATE_SHA  # the set was frozen before the drafter was written
    assert report["requests"] == 30
    assert report["rate"] >= 0.9, [r for r in report["results"] if not r["pass"]]
    audit = report["notification_audit"]
    assert report["gate"]["notifications_without_matching_rule"] == 0
    assert audit["with_drafted_rules"]["alerts_queued_or_sent"] > 0  # the audit really sent alerts
    assert audit["after_undo"]["alerts_from_undone_rules"] == 0
    assert report["gate"]["met"]


# -- drafts change nothing; confirming needs the owner or a manager --------------------------------------------
def test_draft_is_read_only_and_confirm_needs_owner_or_manager(app, client):
    h, org, cam, zone = _shop(client, "p7-draft@example.com")
    before = _rule_rows()
    d = _draft(client, h, NIGHT_RULE)
    assert d["action"] == "create" and d["source"] == "built-in"
    assert d["rule"]["event_types"] == ["intrusion"] and d["rule"]["zone_ids"] == [zone.id]
    assert d["rule"]["schedule"]["start"] == "22:00" and d["rule"]["schedule"]["end"] == "06:00"
    assert "spec" not in d
    assert _rule_rows() == before  # nothing saved by drafting

    chat = client.post("/api/assistant/chat", headers=h, json={"question": NIGHT_RULE}).get_json()
    assert chat["intent"] == "rule_draft" and chat["draft"]["action"] == "create"
    assert _rule_rows() == before  # nor by the chat

    body = {"action": "create", "rule": d["rule"], "request_text": NIGHT_RULE}
    installer = _token_for(app, org, "installer", "p7-inst@example.com")
    assert client.post("/api/assistant/rule-draft/confirm", headers=installer, json=body).status_code == 403
    assert _rule_rows() == before
    manager = _token_for(app, org, "manager", "p7-mgr@example.com")
    res = client.post("/api/assistant/rule-draft/confirm", headers=manager, json=body)
    assert res.status_code == 201, res.get_json()
    out = res.get_json()
    rule = db.session.get(AlertRule, out["rule"]["id"])
    assert rule.event_types == ["intrusion"] and rule.zone_ids == [zone.id]
    change = db.session.get(RuleChange, out["change_ids"][0])
    assert change.action == "create" and change.source == "assistant" and change.request_text == NIGHT_RULE
    assert AuditLog.query.filter_by(organization_id=org, action="ASSISTANT_RULE_CONFIRMED").count() == 1

    # Undo from the draft card removes it again.
    assert client.post(f"/api/alert-rules/changes/{change.id}/undo", headers=h, json={}).status_code == 200
    assert db.session.get(AlertRule, rule.id) is None


def test_chat_questions_are_not_taken_as_rule_requests(client):
    h, *_ = _shop(client, "p7-route@example.com")
    for q in ("How many alerts today?", "Tell me how many people came in yesterday", "Which rule sent the most alerts?"):
        res = client.post("/api/assistant/chat", headers=h, json={"question": q}).get_json()
        assert res.get("intent") != "rule_draft", q


def test_refuses_new_people_and_unmeasurable_requests(client):
    h, *_ = _shop(client, "p7-refuse@example.com")
    before = _rule_rows()
    assert _draft(client, h, "Also send these alerts to my brother on 9876543210")["action"] == "refuse"
    assert _draft(client, h, "Tell me when a customer looks unhappy")["action"] == "refuse"
    assert _rule_rows() == before


def test_asks_what_to_watch_and_follow_up_picks_it(client):
    h, org, cam, zone = _shop(client, "p7-kind@example.com")
    d = _draft(client, h, "Create a rule to alert me after 10pm")
    assert d["action"] == "clarify" and d["missing"] == "kind"
    assert "intrusion" in [c["id"] for c in d["choices"]]
    d = _draft(client, h, "Create a rule to alert me after 10pm (watch: intrusion)")  # the card's follow-up
    assert d["action"] == "create" and d["rule"]["event_types"] == ["intrusion"]
    assert d["rule"]["schedule"]["start"] == "22:00"


def test_confirm_draws_missing_zone_and_validates_it(client):
    h, org, cam, _ = _shop(client, "p7-zone@example.com")
    d = _draft(client, h, "Tell me if anyone goes into the godown")
    assert d["zone_needed"], d
    zn = d["zone_needed"]
    base = {"action": "create", "rule": d["rule"], "request_text": "godown"}
    bad = {**base, "zone": {"camera_id": zn["camera_id"], "type": zn["type"], "name": zn["name"],
                            "polygon": [{"x": 0, "y": 0}, {"x": 1, "y": 1}]}}
    assert client.post("/api/assistant/rule-draft/confirm", headers=h, json=bad).status_code == 400
    other_h, *_ = _shop(client, "p7-zone-other@example.com")
    other_cam = client.get("/api/cameras", headers=other_h).get_json()["cameras"][0]["id"]
    foreign = {**bad, "zone": {**bad["zone"], "camera_id": other_cam,
                               "polygon": [{"x": 0, "y": 0}, {"x": 1, "y": 0}, {"x": 1, "y": 1}]}}
    assert client.post("/api/assistant/rule-draft/confirm", headers=h, json=foreign).status_code == 400
    good = {**bad, "zone": {**bad["zone"], "polygon": [{"x": 0.2, "y": 0.2}, {"x": 0.8, "y": 0.2}, {"x": 0.5, "y": 0.9}]}}
    res = client.post("/api/assistant/rule-draft/confirm", headers=h, json=good)
    assert res.status_code == 201, res.get_json()
    rule = res.get_json()["rule"]
    new_zone = db.session.get(Zone, rule["zone_ids"][0])
    assert new_zone.organization_id == org and new_zone.camera_id == zn["camera_id"]
    assert len(new_zone.polygon_json) == 3 and new_zone.name == "Godown"


# -- undo -------------------------------------------------------------------------------------------------------
def test_undo_update_delete_and_later_change_first(client):
    h, org, cam, zone = _shop(client, "p7-undo@example.com")
    res = client.post("/api/alert-rules", headers=h, json={"name": "Door", "event_types": ["intrusion"],
                                                           "min_severity": "medium"})
    assert res.status_code == 201, res.get_json()
    rid = res.get_json()["rule"]["id"]
    c1 = client.put(f"/api/alert-rules/{rid}", headers=h, json={"name": "Door 2"}).get_json()["change_id"]
    c2 = client.put(f"/api/alert-rules/{rid}", headers=h, json={"min_severity": "high"}).get_json()["change_id"]
    res = client.post(f"/api/alert-rules/changes/{c1}/undo", headers=h, json={})
    assert res.status_code == 409 and "later" in res.get_json()["error"]
    assert client.post(f"/api/alert-rules/changes/{c2}/undo", headers=h, json={}).status_code == 200
    assert db.session.get(AlertRule, rid).min_severity == "medium"
    assert client.post(f"/api/alert-rules/changes/{c1}/undo", headers=h, json={}).status_code == 200
    assert db.session.get(AlertRule, rid).name == "Door"
    assert client.post(f"/api/alert-rules/changes/{c1}/undo", headers=h, json={}).status_code == 409  # only once

    c3 = client.delete(f"/api/alert-rules/{rid}", headers=h).get_json()["change_id"]
    assert db.session.get(AlertRule, rid) is None
    assert client.post(f"/api/alert-rules/changes/{c3}/undo", headers=h, json={}).status_code == 200
    back = AlertRule.query.filter_by(organization_id=org, name="Door").one()
    assert back.event_types == ["intrusion"] and back.min_severity == "medium"

    listed = client.get("/api/alert-rules/changes?limit=50", headers=h).get_json()["changes"]
    assert [c["source"] for c in listed].count("undo") == 3


def test_assistant_update_and_starter_fix_are_undoable(client):
    h, org, cam, zone = _shop(client, "p7-upd@example.com")
    starter = AlertRule.query.filter_by(organization_id=org, is_default=True).first()
    d = _draft(client, h, NIGHT_RULE)
    fix = next((w for w in d["warnings"] if w["code"] == "starter_overlap"), None)
    body = {"action": "create", "rule": d["rule"], "request_text": NIGHT_RULE,
            "disable_rule_ids": [fix["rule_id"]] if fix else []}
    out = client.post("/api/assistant/rule-draft/confirm", headers=h, json=body).get_json()
    if fix:
        assert starter is not None and fix["rule_id"] == starter.id
        assert db.session.get(AlertRule, starter.id).enabled is False
        assert len(out["change_ids"]) == 2
    for cid in reversed(out["change_ids"]):
        assert client.post(f"/api/alert-rules/changes/{cid}/undo", headers=h, json={}).status_code == 200
    if starter is not None:
        assert db.session.get(AlertRule, starter.id).enabled is True


# -- isolation --------------------------------------------------------------------------------------------------
def test_other_organisations_cannot_see_undo_or_target_rules(client):
    ha, org_a, *_ = _shop(client, "p7-iso-a@example.com")
    hb, org_b, *_ = _shop(client, "p7-iso-b@example.com")
    rid = client.post("/api/alert-rules", headers=ha, json={"name": "Mine", "event_types": ["intrusion"]}
                      ).get_json()["rule"]["id"]
    cid = RuleChange.query.filter_by(organization_id=org_a, rule_id=rid).first().id
    assert all(c["rule_id"] != rid for c in client.get("/api/alert-rules/changes", headers=hb).get_json()["changes"])
    assert client.post(f"/api/alert-rules/changes/{cid}/undo", headers=hb, json={}).status_code == 409
    assert db.session.get(AlertRule, rid) is not None
    res = client.post("/api/assistant/rule-draft/confirm", headers=hb,
                      json={"action": "delete", "target_id": rid, "request_text": "delete Mine"})
    assert res.status_code == 400 and db.session.get(AlertRule, rid) is not None
    assert "Mine" not in json.dumps(_draft(client, hb, "Turn off the Mine rule"))  # B's drafter never sees A's rules
    assert all(rid not in g["rule_ids"] for g in client.get("/api/alert-rules/organize", headers=hb).get_json()["groups"])


# -- opening hours ----------------------------------------------------------------------------------------------
def test_opening_hours_validation_and_use_in_drafts(client):
    h, org, *_ = _shop(client, "p7-hours@example.com")
    text = "Tell me if anyone enters the store room when the shop is closed"
    d = _draft(client, h, text)
    assert d["action"] == "clarify" and d["missing"] == "opening_hours"
    for bad in ({"days": [], "start": "09:00", "end": "21:00"}, {"days": [7], "start": "09:00", "end": "21:00"},
                {"days": [0], "start": "9am", "end": "21:00"}, {"days": [0], "start": "09:00", "end": "09:00"}):
        assert client.put("/api/settings/alerts", headers=h, json={"opening_hours": bad}).status_code == 400, bad
    ok = {"days": [5, 0, 1, 2, 3, 4], "start": "09:00", "end": "21:00"}
    assert client.put("/api/settings/alerts", headers=h, json={"opening_hours": ok}).status_code == 200
    org_d = client.get("/api/settings/alerts", headers=h).get_json()["organization"]
    assert org_d["opening_hours"] == {"days": [0, 1, 2, 3, 4, 5], "start": "09:00", "end": "21:00"}
    d = _draft(client, h, text)
    assert d["action"] == "create"
    assert d["rule"]["schedule"]["start"] == "21:00" and d["rule"]["schedule"]["end"] == "09:00"
    assert client.put("/api/settings/alerts", headers=h, json={"opening_hours": {}}).status_code == 200
    assert not client.get("/api/settings/alerts", headers=h).get_json()["organization"]["opening_hours"]


# -- baseline and daily summary ---------------------------------------------------------------------------------
def test_rule_baseline_reports_trend_only_with_enough_history(client):
    from backend.app import rule_metrics

    h, org, cam, zone = _shop(client, "p7-base@example.com")
    rid = client.post("/api/alert-rules", headers=h, json={"name": "Any intrusion", "event_types": ["intrusion"]}
                      ).get_json()["rule"]["id"]
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    row = next(r for r in rule_metrics.baselines(org, now=now) if r["rule_id"] == rid)
    assert row["enough_history"] is False and row["baseline_per_day"] is None  # a new shop has no usual level

    from backend.app.models import Organization
    db.session.get(Organization, org).created_at = now - timedelta(days=40)
    for day in range(8, 36):  # one a day for four weeks before the recent window ...
        db.session.add(Event(organization_id=org, camera_id=cam["id"], type="intrusion", severity="high",
                             occurred_at=now - timedelta(days=day, hours=1)))
    for day in range(0, 7):  # ... then three a day in the last week
        for k in range(3):
            db.session.add(Event(organization_id=org, camera_id=cam["id"], type="intrusion", severity="high",
                                 occurred_at=now - timedelta(days=day, hours=2 + k)))
    db.session.add(Event(organization_id=org, camera_id=cam["id"], type="loitering", severity="high",
                         occurred_at=now - timedelta(hours=1)))  # another kind does not count
    db.session.commit()
    row = next(r for r in rule_metrics.baselines(org, now=now) if r["rule_id"] == rid)
    assert row["events"] == 21 and row["per_day"] == 3.0
    assert row["enough_history"] is True and row["trend"] == "higher"
    assert 0.9 <= row["baseline_per_day"] <= 1.1
    api_row = next(r for r in client.get("/api/alert-rules/baseline", headers=h).get_json()["rules"]
                   if r["rule_id"] == rid)
    assert "well above usual" in api_row["text"]


def test_daily_summary_lists_alerts_per_rule(client):
    from backend.app import reports

    h, org, cam, zone = _shop(client, "p7-report@example.com")
    rule = AlertRule(organization_id=org, name="Night store", event_types=["intrusion"])
    db.session.add(rule)
    db.session.flush()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    e = Event(organization_id=org, camera_id=cam["id"], type="intrusion", severity="high",
              occurred_at=now - timedelta(minutes=30))
    db.session.add(e)
    db.session.flush()
    for status, reason in (("sent", None), ("sent", None), ("suppressed", "cooldown")):
        db.session.add(AlertDelivery(organization_id=org, event_id=e.id, rule_id=rule.id, rule_name=rule.name, kind="alert",
                                     status=status, reason=reason, created_at=now - timedelta(minutes=20)))
    db.session.commit()
    rep = reports.period_report(org, "day", date.today())
    assert rep["alerts"]["by_rule"]["Night store"]["sent"] == 2
    assert rep["alerts"]["by_rule"]["Night store"]["held_back"] == {"cooldown": 1}
    assert "Night store: 2 sent" in reports.report_text(rep)


# -- the local model path ---------------------------------------------------------------------------------------
def test_local_model_drafts_and_falls_back_to_builtin(app, client):
    h, org, cam, zone = _shop(client, "p7-model@example.com")
    app.config.update(ASSISTANT_PROVIDER="local", ASSISTANT_LOCAL_MODEL="fake-model")
    seen = []

    def fake_post(url, body, timeout):
        seen.append(body)
        spec = {"action": "create", "kinds": ["intrusion"], "places": ["store room"],
                "schedule": {"kind": "night"}, "refuse": None}
        return {"message": {"content": json.dumps(spec)}}

    app.extensions["assistant_local_post"] = fake_post
    try:
        d = _draft(client, h, "anyone in the store room after dark, let me know")
        assert seen and seen[0]["format"] and seen[0]["options"]["temperature"] == 0  # JSON schema output
        assert d["source"] == "local model" and d["rule"]["zone_ids"] == [zone.id]

        def broken(url, body, timeout):
            raise OSError("connection refused")

        app.extensions["assistant_local_post"] = broken
        d = _draft(client, h, NIGHT_RULE)  # the model is down: the built-in parser still drafts it
        assert d["source"] == "built-in" and d["rule"]["zone_ids"] == [zone.id]

        def adds_people(url, body, timeout):
            return {"message": {"content": json.dumps({"action": "create", "kinds": ["intrusion"], "places": []})}}

        app.extensions["assistant_local_post"] = adds_people
        d = _draft(client, h, "Send the store room alerts to my brother too")
        assert d["action"] == "refuse"  # adding people is always caught by the built-in check, whatever the model says
    finally:
        app.extensions.pop("assistant_local_post", None)


@pytest.mark.parametrize("text", ["", "x" * 501])
def test_draft_input_is_validated(client, text):
    h, *_ = _shop(client, f"p7-val{len(text)}@example.com")
    assert client.post("/api/assistant/rule-draft", headers=h, json={"text": text}).status_code == 400


def test_hybrid_asks_the_model_only_when_nothing_to_watch_was_found(app, client):
    h, org, cam, zone = _shop(client, "p7-hybrid@example.com")
    client.post("/api/cameras", headers=h, json={"name": "Gate", "rtsp_url": "rtsp://127.0.0.1:8554/g"})
    app.config.update(ASSISTANT_PROVIDER="hybrid", ASSISTANT_LOCAL_MODEL="fake-model")
    calls = []

    def fake_post(url, body, timeout):
        calls.append(body["messages"][-1]["content"])
        return {"message": {"content": json.dumps({"action": "create", "kinds": ["intrusion"],
                                                   "places": ["store room"], "schedule": {"kind": "any"}})}}

    app.extensions["assistant_local_post"] = fake_post
    try:
        assert _draft(client, h, "Tell me if anyone is in the warehouse")["action"] == "clarify"  # which camera?
        assert _draft(client, h, "Tell me when a shoplifter takes something")["action"] == "refuse"
        assert _draft(client, h, NIGHT_RULE)["source"] == "built-in"
        assert calls == []  # built-in questions, refusals and drafts are never handed to the model
        d = _draft(client, h, "Create a rule to alert me after 10pm")  # nothing to watch: the model may help
        assert calls == ["Create a rule to alert me after 10pm"] and d["source"] == "local model"
    finally:
        app.extensions.pop("assistant_local_post", None)


@pytest.mark.parametrize("text,kind,place,seconds", [
    # Found by the 2026-12-27 holdout sets.
    ("Let me know if a vehicle is stuck at the gate for half an hour", "vehicle_gate_dwell", "gate", 1800),
    ("Tell me when a car waits at the gate for an hour", "vehicle_gate_dwell", "gate", 3600),
    ("अगर गेट पर कोई गाड़ी 20 मिनट से ज़्यादा रुके तो बताओ", "vehicle_gate_dwell", "gate", 1200),
    ("गेट पर आधे घंटे से ट्रक खड़ा हो तो बताओ", "vehicle_gate_dwell", "gate", 1800),
])
def test_parser_reads_durations_and_local_vehicle_words(text, kind, place, seconds):
    from backend.app.assistant import rule_parse
    spec = rule_parse.parse(text)
    assert spec["action"] == "create" and spec["refuse"] is None
    assert spec["kinds"] == [kind] and place in spec["places"] and spec["duration_seconds"] == seconds

