"""Phase 8 (plan v2): the business advisor and business packs. Packs only add rules CamTrack can measure, only after
confirmation, and every added rule can be undone; suggestions based on data cite their evidence and every number in
them is checked; the gate eval on the five frozen business profiles; the assistant's advice reply; and the
word-boundary fix for requests about things a camera cannot measure."""

import importlib.util
from datetime import timedelta, timezone
from pathlib import Path

from backend.app import advisor, alerts as alert_engine, business_packs
from backend.app.assistant import rule_parse
from backend.app.assistant.grounding import unverified_numbers
from backend.app.extensions import db
from backend.app.models import AlertDelivery, AlertRule, AuditLog, Event, Organization, RuleChange, User, Zone

ROOT = Path(__file__).resolve().parents[1]
OPEN = {"days": [0, 1, 2, 3, 4, 5], "start": "09:00", "end": "21:00"}
SQUARE = [{"x": 0.1, "y": 0.1}, {"x": 0.9, "y": 0.1}, {"x": 0.9, "y": 0.9}]


def _register(client, email):
    res = client.post("/api/auth/register", json={"organization_name": email, "name": "Owner", "email": email,
                                                  "password": "password123"})
    assert res.status_code == 201
    body = res.get_json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["organization_id"]


def _token_for(org, role, email):
    from flask_jwt_extended import create_access_token

    user = User(organization_id=org, email=email, name=role.title(), password_hash="x", role=role)
    db.session.add(user)
    db.session.commit()
    token = create_access_token(identity=str(user.id), additional_claims={"org_id": org, "role": role})
    return {"Authorization": f"Bearer {token}"}


def _camera(client, h, name):
    res = client.post("/api/cameras", headers=h, json={"name": name, "rtsp_url": "rtsp://127.0.0.1:8554/x"})
    assert res.status_code == 201, res.get_json()
    return res.get_json()["id"]


def _open_hours(org_id, oh=OPEN):
    db.session.get(Organization, org_id).opening_hours = oh
    db.session.commit()


def test_every_pack_rule_is_measurable_and_valid(app, client):
    h, org_id = _register(client, "p8-valid@example.com")
    _open_hours(org_id)
    org = db.session.get(Organization, org_id)
    from backend.app import metric_catalogue

    for key, pack in business_packs.PACKS.items():
        assert pack["rules"], key
        for item in pack["rules"]:
            for t in item["event_types"]:
                assert metric_catalogue.metric(t) is not None, (key, t)
                assert "experimental" not in t, (key, t)  # packs never switch on heuristic detectors
            data, why_not = business_packs.rule_fields(item, org)
            assert why_not is None, (key, item["key"], why_not)
            _, err = alert_engine.validate_rule(data, org_id)
            assert err is None, (key, item["key"], err)
        for m in pack["watch"]:
            assert metric_catalogue.metric(m) is not None, (key, m)


def _retail_cameras(client, h, org_id):
    """Cameras with the retail pack's zones, and the profile saying what each camera sees."""
    billing, entrance, store = (_camera(client, h, n) for n in ("Billing", "Entrance", "Store"))
    for cam, name, ztype in ((billing, "Billing counter", "counter"), (billing, "Billing queue", "queue"),
                             (entrance, "Door line", "line"), (store, "Store room", "intrusion")):
        db.session.add(Zone(organization_id=org_id, camera_id=cam, name=name, type=ztype, polygon_json=SQUARE))
    db.session.commit()
    res = client.put("/api/advisor/profile", headers=h, json={"business_type": "retail", "camera_views": {
        "Billing": "billing_counter", "Entrance": "entrance", "Store": "store_room"}})
    assert res.status_code == 200


def _apply(client, h, key):
    token = client.get(f"/api/advisor/packs/{key}", headers=h).get_json()["preview_token"]
    return client.post(f"/api/advisor/packs/{key}/apply", headers=h, json={"confirm": True, "preview_token": token})


def test_pack_preview_apply_confirm_duplicate_and_undo(app, client):
    h, org_id = _register(client, "p8-apply@example.com")
    pv = client.get("/api/advisor/packs/retail", headers=h).get_json()
    assert all(r["status"] == "skip" for r in pv["rules"])  # no cameras yet: nothing can be added
    _retail_cameras(client, h, org_id)
    before = AlertRule.query.filter_by(organization_id=org_id).count()
    # Without opening hours the rules that run 'during opening hours' or 'after closing' are skipped, with a reason
    pv = client.get("/api/advisor/packs/retail", headers=h).get_json()
    timed = [r for r in pv["rules"] if r["key"] != "camera_problems"]
    assert all(r["status"] == "skip" and "opening hours" in r["reason"] for r in timed)
    assert AlertRule.query.filter_by(organization_id=org_id).count() == before  # preview changes nothing
    _open_hours(org_id)
    pv = client.get("/api/advisor/packs/retail", headers=h).get_json()
    assert all(r["status"] == "add" for r in pv["rules"]) and pv["applied"] is False
    assert pv["placement"] and pv["checklist"] and pv["not_included"]
    assert all(z["drawn"] for z in pv["zones"])
    # Applying needs an explicit confirmation of the preview that was shown
    url = "/api/advisor/packs/retail/apply"
    assert client.post(url, headers=h, json={"preview_token": pv["preview_token"]}).status_code == 400
    assert client.post(url, headers=h, json={"confirm": True}).status_code == 400
    assert client.post(url, headers=h, json={"confirm": True, "preview_token": "stale"}).status_code == 409
    assert AlertRule.query.filter_by(organization_id=org_id).count() == before
    res = client.post(url, headers=h, json={"confirm": True, "preview_token": pv["preview_token"]})
    assert res.status_code == 200
    out = res.get_json()
    assert len(out["created"]) == len(business_packs.PACKS["retail"]["rules"]) == len(out["change_ids"])
    counter_rule = next(r for r in out["created"] if r["event_types"] == ["counter_unstaffed"])
    assert counter_rule["zone_ids"]  # scoped to the counter zone, not every zone in the shop
    changes = RuleChange.query.filter(RuleChange.id.in_(out["change_ids"])).all()
    assert all(c.source == "pack" and c.action == "create" for c in changes)
    assert AuditLog.query.filter_by(organization_id=org_id, action="APPLY_BUSINESS_PACK").count() == 1
    assert db.session.get(Organization, org_id).business_type == "retail"
    # A second apply adds nothing: every rule is already there
    assert _apply(client, h, "retail").status_code == 409
    assert AlertRule.query.filter_by(organization_id=org_id).count() == before + len(out["created"])
    assert next(p for p in client.get("/api/advisor/packs", headers=h).get_json()["packs"]
                if p["key"] == "retail")["applied"] is True
    # Every added rule can be undone
    for cid in out["change_ids"]:
        assert client.post(f"/api/alert-rules/changes/{cid}/undo", headers=h).status_code == 200
    names = {r["name"] for r in out["created"]}
    assert not AlertRule.query.filter(AlertRule.organization_id == org_id, AlertRule.name.in_(names)).count()
    assert business_packs.applied(org_id, "retail") is False


def test_only_owner_or_manager_change_profile_or_packs(app, client):
    h, org_id = _register(client, "p8-role@example.com")
    _open_hours(org_id)
    inst = _token_for(org_id, "installer", "p8-inst@example.com")
    assert client.get("/api/advisor/suggestions", headers=inst).status_code == 200
    assert client.get("/api/advisor/packs/clinic", headers=inst).status_code == 200
    assert client.post("/api/advisor/packs/clinic/apply", headers=inst, json={"confirm": True}).status_code == 403
    assert client.put("/api/advisor/profile", headers=inst, json={"goals": ["security"]}).status_code == 403
    mgr = _token_for(org_id, "manager", "p8-mgr@example.com")
    _camera(client, h, "Front")
    assert _apply(client, mgr, "clinic").status_code == 200  # the camera-health rule needs no zone
    assert client.get("/api/advisor/packs/nope", headers=h).status_code == 404


def test_profile_validation_and_storage(app, client):
    h, org_id = _register(client, "p8-prof@example.com")
    _camera(client, h, "Front")
    opts = client.get("/api/advisor/profile", headers=h).get_json()
    assert opts["options"]["cameras"] == ["Front"] and len(opts["options"]["business_types"]) == 5
    bad = [{"business_type": "casino"}, {"goals": ["spy"]}, {"camera_views": {"Nope": "entrance"}},
           {"camera_views": {"Front": "bedroom"}}]
    for body in bad:
        assert client.put("/api/advisor/profile", headers=h, json=body).status_code == 400, body
    res = client.put("/api/advisor/profile", headers=h, json={"business_type": "restaurant",
                                                              "goals": ["queues", "security"],
                                                              "camera_views": {"Front": "entrance"}})
    assert res.status_code == 200
    org = db.session.get(Organization, org_id)
    assert org.business_type == "restaurant"
    assert org.business_profile == {"goals": ["queues", "security"], "camera_views": {"Front": "entrance"}}
    assert AuditLog.query.filter_by(organization_id=org_id, action="UPDATE_BUSINESS_PROFILE").count() == 1


def _seed_shop(client, email):
    """A shop with a counter zone, a store room, opening hours, a Telegram channel and two weeks of events."""
    h, org_id = _register(client, email)
    _open_hours(org_id, {"days": list(range(7)), "start": "09:00", "end": "21:00"})
    cam = _camera(client, h, "Billing")
    store = _camera(client, h, "Store")
    _camera(client, h, "Spare")
    db.session.add(Zone(organization_id=org_id, camera_id=cam, name="Counter", type="counter", polygon_json=SQUARE))
    db.session.add(Zone(organization_id=org_id, camera_id=store, name="Store room", type="intrusion",
                        polygon_json=SQUARE))
    from backend.app.models import AlertChannel

    db.session.add(AlertChannel(organization_id=org_id, type="telegram",
                                config_json={"chat_id": "1", "bot_token_encrypted": "test-placeholder"}))
    rule = AlertRule(organization_id=org_id, name="Loiter 2 min", event_types=["loitering"], min_severity="low")
    db.session.add(rule)
    db.session.flush()
    now = alert_engine.utcnow().replace(minute=0, second=0, microsecond=0)
    zone = alert_engine.org_zone(db.session.get(Organization, org_id))
    for d in range(1, 13):
        day = now - timedelta(days=d)
        for _ in range(2):  # empty counter at 13:00 local
            local = day.replace(tzinfo=timezone.utc).astimezone(zone).replace(hour=13, minute=10)
            t = local.astimezone(timezone.utc).replace(tzinfo=None)
            db.session.add(Event(organization_id=org_id, camera_id=cam, type="counter_unstaffed", occurred_at=t))
        local = day.replace(tzinfo=timezone.utc).astimezone(zone).replace(hour=2, minute=5)
        t = local.astimezone(timezone.utc).replace(tzinfo=None)
        db.session.add(Event(organization_id=org_id, camera_id=store, type="intrusion", occurred_at=t,
                             severity="high"))
        e = Event(organization_id=org_id, camera_id=cam, type="loitering", occurred_at=t, feedback="down")
        db.session.add(e)
        db.session.flush()
        db.session.add(AlertDelivery(organization_id=org_id, kind="alert", event_id=e.id, rule_id=rule.id,
                                     rule_name=rule.name, status="sent", created_at=t))
    db.session.commit()
    return h, org_id


def test_suggestions_cite_their_evidence(app, client):
    h, org_id = _seed_shop(client, "p8-cite@example.com")
    rules_before = AlertRule.query.filter_by(organization_id=org_id).count()
    res = client.get("/api/advisor/suggestions", headers=h).get_json()
    sugs = {s["signal"]: s for s in res["suggestions"]}
    assert res["dropped_uncited"] == 0
    for signal in ("counter_gap", "after_hours_activity", "noisy_rule", "zone_missing", "pack"):
        assert signal in sugs, (signal, list(sugs))
    assert "13:00" in sugs["counter_gap"]["title"]
    assert "Store" in {s["subject"] for s in res["suggestions"] if s["signal"] == "after_hours_activity"}
    assert "Counter" in sugs["counter_gap"]["draft_text"]  # drafts use the shop's own zone names
    assert sugs["noisy_rule"]["subject"] == "Loiter 2 min"
    assert "no_channel" not in sugs and "opening_hours" not in sugs
    for s in res["suggestions"]:
        if s["basis"] == "data":
            assert s["evidence"], s["id"]
        labels = s["subject"] + " " + " ".join(["Loiter 2 min", "Billing", "Store", "Spare", "Counter"])
        assert unverified_numbers(s["title"] + " " + s["text"],
                                  [s["evidence"]] if s["basis"] == "data" else [], labels) == [], s["id"]
    # Suggestions are read-only
    assert AlertRule.query.filter_by(organization_id=org_id).count() == rules_before


def test_suggestion_with_an_uncited_number_is_dropped(app, client, monkeypatch):
    h, org_id = _seed_shop(client, "p8-drop@example.com")
    real = advisor._s

    def lying(sid, signal, kind, title, text, priority, **kw):
        if signal == "counter_gap":
            text += " That costs you 4000 rupees a week."
        return real(sid, signal, kind, title, text, priority, **kw)

    monkeypatch.setattr(advisor, "_s", lying)
    res = advisor.suggest(org_id)
    assert "counter_gap" in res["dropped"] and res["dropped_uncited"] == 1
    assert all(s["signal"] != "counter_gap" for s in res["suggestions"])


def test_suggestions_and_packs_are_per_organisation(app, client):
    ha, org_a = _seed_shop(client, "p8-a@example.com")
    hb, org_b = _register(client, "p8-b@example.com")
    _open_hours(org_a)
    assert _apply(client, ha, "retail").status_code == 200
    b = client.get("/api/advisor/suggestions", headers=hb).get_json()["suggestions"]
    assert not any(s["subject"] in ("Store", "Billing", "Loiter 2 min") for s in b)
    assert client.get("/api/advisor/packs/retail", headers=hb).get_json()["applied"] is False
    assert not AlertRule.query.filter_by(organization_id=org_b).filter(AlertRule.name.like("%billing%")).count()


def test_assistant_advice_reply(app, client):
    h, org_id = _seed_shop(client, "p8-chat@example.com")
    res = client.post("/api/assistant/chat", headers=h, json={"question": "What should I set up for my shop?"})
    body = res.get_json()
    assert res.status_code == 200 and body["intent"] == "advice" and not body["refused"]
    assert body["unverified_numbers"] == [] and body["sources"][0]["href"] == "/suggestions"
    assert body["answer"].count("\n- ") >= 1
    for q in ("Any suggestions?", "என் கடைக்கு பரிந்துரை சொல்லுங்கள்", "मेरी दुकान के लिए सुझाव दो"):
        assert client.post("/api/assistant/chat", headers=h, json={"question": q}).get_json()["intent"] == "advice", q
    nxt = client.post("/api/assistant/chat", headers=h, json={"question": "What should I do next?"}).get_json()
    assert nxt["intent"] != "advice"
    for q in ("Tell me if anyone enters the store room at night",
              "Can you suggest a rule to tell me if the counter is empty for 5 minutes?"):
        assert client.post("/api/assistant/chat", headers=h, json={"question": q}).get_json()["intent"] == \
            "rule_draft", q


def test_unmeasurable_words_match_whole_words_only():
    ok = ["Alert me about an intruder in the store room at night", "Tell me if anyone enters the High-voltage bay "
          "when the shop is closed", "Tell me if someone enters the storage room after closing",
          "Tell me if anyone enters the stock room at night", "Tell me if anyone enters the garage at night"]
    for t in ok:
        assert rule_parse.parse(t)["action"] == "create", t
    for t in ["Tell me if someone steals from the shelf", "Alert me if customers look unhappy",
              "Tell me when stock runs out", "Alert me if staff are not wearing a helmet", "Count my sales"]:
        assert rule_parse.parse(t).get("refuse") == "not_measurable", t


def _load_eval():
    spec = importlib.util.spec_from_file_location("advisor_eval", ROOT / "scripts" / "advisor_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_phase8_gate_eval(tmp_path):
    ev = _load_eval()
    assert ev.sha256(ev.FIXTURE) == ev.FIXTURE_SHA  # the gate set is frozen
    rep = ev.run(tmp_path / "p8.json", sheet=False)
    s = rep["summary"]
    assert s["profiles"] == 5 and s["suggestions"] > 0
    assert s["citation_gate"] and s["uncited"] == 0 and s["no_evidence"] == 0
    assert s["recompute_gate"], [p["recount_problems"] for p in rep["profiles"]]
    assert s["must_not_gate"], [p["must_not_violations"] for p in rep["profiles"]]
    assert s["drafts_gate"], [p["drafts"] for p in rep["profiles"]]
    assert s["expected_found"] / s["expected"] >= 0.8  # recall proxy; usefulness is the owner's judgment
