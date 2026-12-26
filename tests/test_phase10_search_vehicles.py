"""Phase 10 (plan v2): plain-language search and vehicle intelligence.

All data here is synthetic. The labelled query set checks the query parser on phrasings written by the developer;
it is not search precision on real footage (that comes from the owner's marks, tested below as a mechanism). No
plate reader is installed, so plate text in these tests is supplied directly: they test what CamTrack does with a
plate read, not how well any model reads plates.
"""

import importlib.util
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.app import alerts, exceptions_check as xc, smart_search, vehicles
from backend.app.assistant import engine
from backend.app.assistant.tools import Ctx
from backend.app.extensions import db
from backend.app.models import (AlertDelivery, AuditLog, Camera, EdgeAgent, Event, GateRegisterEntry, Organization,
                                User, VehicleListEntry, Zone)
from edge_core import plates
from edge_core.crypto import encrypt_secret
from edge_core.plate_reader import read_crop

ROOT = Path(__file__).resolve().parents[1]
SQUARE = [{"x": 0.0, "y": 0.0}, {"x": 1.0, "y": 0.0}, {"x": 1.0, "y": 1.0}, {"x": 0.0, "y": 1.0}]


def _register(client, email):
    res = client.post("/api/auth/register", json={"organization_name": email, "name": "Owner", "email": email,
                                                  "password": "password123"})
    assert res.status_code == 201
    body = res.get_json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["organization_id"], body["user"]["id"]


def _token_for(org, role, email):
    from flask_jwt_extended import create_access_token

    user = User(organization_id=org, email=email, name=role.title(), password_hash="x", role=role)
    db.session.add(user)
    db.session.commit()
    token = create_access_token(identity=str(user.id), additional_claims={"org_id": org, "role": role})
    return {"Authorization": f"Bearer {token}"}, user.id


def _paired(client, email):
    from backend.app import edge_routes

    edge_routes._PAIR_ATTEMPTS.clear()
    h, org_id, uid = _register(client, email)
    site = client.post("/api/sites", headers=h, json={"name": "Yard"}).get_json()
    code = client.post(f"/api/sites/{site['id']}/pairing-code", headers=h, json={}).get_json()["code"]
    paired = client.post("/api/edge/pair", json={"code": code, "agent_name": "Gate PC"}).get_json()
    agent = db.session.get(EdgeAgent, paired["agent_id"])
    cam = Camera(organization_id=org_id, site_id=site["id"], edge_agent_id=agent.id, name="Main Gate",
                 rtsp_url_encrypted=encrypt_secret("rtsp://127.0.0.1/gate", client.application.config["FERNET_KEY"]),
                 rtsp_url_masked="rtsp://***@h/")
    db.session.add(cam)
    db.session.commit()
    db.session.add(Zone(organization_id=org_id, camera_id=cam.id, name="Gate lane", type="gate", polygon_json=SQUARE))
    db.session.commit()
    return h, org_id, uid, site["id"], cam, {"X-API-Key": paired["api_key"]}


def _vehicle(client, ak, cam, plate=None, label="truck", when=None, track=1):
    meta = {"label": label, "track_id": track, "source": "edge_onnx"}
    if plate is not None:
        meta["plate_text"] = plate
        meta["plate_confidence"] = 0.91
    body = {"camera_id": cam.id, "type": "vehicle_gate_entry", "severity": "low", "meta_json": meta}
    if when is not None:
        body["occurred_at"] = when.replace(tzinfo=timezone.utc).isoformat()
    res = client.post("/api/edge/events", headers=ak, json=body)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["event"]


# -- plate text ---------------------------------------------------------------------------------------------------
def test_plate_format_repair_and_matching():
    assert plates.check_format("tn-09 ab 1234")["display"] == "TN 09 AB 1234"
    assert plates.check_format("DL3CAB1234")["display"] == "DL 3C AB 1234"
    assert plates.check_format("22BH1234AA")["kind"] == "bh_series"
    assert not plates.check_format("XX09AB1234")["valid"]  # not a state code
    assert not plates.check_format("TN0AB1234")["valid"]  # district 0
    fixed = plates.repair("TNO9AB1Z34")  # O for 0, Z for 2
    assert fixed["valid"] and fixed["plate"] == "TN09AB1234" and fixed["substitutions"] == 2
    assert plates.repair("7N09AB1234")["plate"] == "TN09AB1234"
    assert not plates.repair("ABCDEFG")["valid"]
    # look-alikes are cheap, other differences are not
    assert plates.plate_distance("TN09AB1234", "TN09A81234") == 0.25
    assert plates.plate_distance("TN09AB1234", "TN09AB1235") == 1.0
    hit = plates.best_match("TN09A81234", [(1, "TN09AB1234"), (2, "KA01AB1234")])
    assert hit["key"] == 1 and not hit["exact"]
    # two list plates equally close: no match rather than a guess
    assert plates.best_match("TN09AB1234", [(1, "TN09AB1235"), (2, "TN09AB1236")]) is None
    score = plates.score_reads([("TN09AB1234", "TN09AB1234"), (None, "KA01AB0001"), ("MH12DE1438", "MH12DE1433")])
    assert score == {"plates": 3, "exact": 1, "exact_pct": 33.3, "not_read": 1, "cer_pct": 36.7}


def test_plate_reader_slot_is_empty_and_safe():
    import numpy as np

    from edge_core import plate_reader

    assert plate_reader.load_reader() is None and plate_reader.available() == []
    frame = np.zeros((200, 300, 3), dtype=np.uint8)
    assert read_crop(None, frame, [0, 0, 100, 100]) is None
    assert read_crop(lambda crop: {"text": "TN09AB1234", "confidence": 0.8}, frame, [10, 10, 120, 90]) == \
        {"plate_text": "TN09AB1234", "plate_confidence": 0.8}

    def broken(crop):
        raise RuntimeError("model crashed")
    assert read_crop(broken, frame, [10, 10, 120, 90]) is None  # never stops the camera loop
    assert read_crop(lambda crop: {"text": "X"}, frame, [10, 10, 15, 15]) is None  # box too small


def test_gate_analyzer_reads_plate_only_with_a_reader():
    sys.path.insert(0, str(ROOT / "edge-agent"))
    import numpy as np
    from analyzers import AnalyzerPipeline

    frame = np.zeros((360, 640, 3), dtype=np.uint8)
    zones = [{"id": 5, "type": "gate", "polygon_json": SQUARE}]
    track = {"track_id": 9, "label": "truck", "confidence": 0.9, "centroid": [0.5, 0.5], "bbox": [0.3, 0.3, 0.7, 0.8]}
    plain = AnalyzerPipeline()
    ev = [e for e in plain.run(frame, [], [track], zones, now=1.0) if e["event_type"] == "vehicle_gate_entry"]
    assert ev and "plate_text" not in ev[0]["meta"]
    reading = AnalyzerPipeline()
    reading.plate_reader = lambda crop: {"text": "TN09AB1234", "confidence": 0.77}
    ev = [e for e in reading.run(frame, [], [track], zones, now=1.0) if e["event_type"] == "vehicle_gate_entry"]
    assert ev[0]["meta"]["plate_text"] == "TN09AB1234" and ev[0]["meta"]["plate_confidence"] == 0.77


# -- search parser and labelled set ------------------------------------------------------------------------------
def test_labelled_query_set(app):
    spec = importlib.util.spec_from_file_location("search_eval", ROOT / "scripts" / "search_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    org = Organization(name="Search set")
    db.session.add(org)
    db.session.commit()
    data = mod.load()
    result = mod.evaluate(org.id, data, mod.seed(org.id, data))
    misses = [r for r in result["rows"] if not r["ok"]]
    assert result["queries"] == 30
    assert not misses, misses
    assert result["precision_pct"] == 100.0 and result["recall_pct"] == 100.0


def test_parser_reports_what_it_used_and_never_invents_a_plate(app):
    org = Organization(name="Parser")
    db.session.add(org)
    db.session.commit()
    now = datetime(2026, 12, 26, 5, 0)  # 10:30 IST
    for q in ["between 8pm and 9pm yesterday", "last 10 days", "on 24 dec 2025", "after 10:30 pm", "2026-12-24",
              "camera 12 at 10am", "top 100 alerts", "queue 2 hours"]:
        assert "plate" not in smart_search.parse(q, org.id, now)["filters"], q
    res = smart_search.run("blue lorry near the warehouse", org.id, now_utc=now)
    assert res["mode"] == "filters"
    assert set(res["not_understood"]) == {"blue", "warehouse"}  # said out loud, not silently dropped
    nothing = smart_search.run("purple elephant", org.id, now_utc=now)
    assert nothing["mode"] == "none" and nothing["events"] == [] and nothing["note"]


# -- search API ---------------------------------------------------------------------------------------------------
def test_search_api_roles_isolation_and_owner_marks(client, app):
    h, org_id, uid, site_id, cam, ak = _paired(client, "p10-search@example.com")
    org = db.session.get(Organization, org_id)
    org.plate_reading_enabled = True
    db.session.commit()
    evt = _vehicle(client, ak, cam, plate="TN 09 AB 1234")
    assert client.get("/api/search?q=trucks").status_code == 401
    assert client.get("/api/search?q=", headers=h).status_code == 400
    assert client.get("/api/search?q=" + "x" * 201, headers=h).status_code == 400

    res = client.get("/api/search?q=trucks at main gate", headers=h).get_json()
    assert [e["id"] for e in res["events"]] == [evt["id"]] and res["events"][0]["plate"] == "TN09AB1234"
    assert {c["kind"] for c in res["understood"]} == {"type", "vehicle", "camera"}
    assert client.get("/api/search?q=TN09AB1234", headers=h).get_json()["total"] == 1

    # an installer sees the event but not the plate, and cannot search by plate
    ih, _ = _token_for(org_id, "installer", "p10-inst@example.com")
    staff = client.get("/api/search?q=trucks", headers=ih).get_json()
    assert staff["total"] == 1 and staff["events"][0]["plate"] is None
    assert "plate_norm" not in staff["events"][0]["meta_json"]
    assert client.get("/api/search?q=TN09AB1234", headers=ih).get_json()["events"] == []
    listed = client.get("/api/events", headers=ih).get_json()["events"]
    assert all("plate_norm" not in e["meta_json"] for e in listed)
    assert "plate_norm" not in client.get(f"/api/events/{evt['id']}", headers=ih).get_json()["meta_json"]
    assert "plate_norm" in client.get(f"/api/events/{evt['id']}", headers=h).get_json()["meta_json"]

    # another shop finds nothing
    oh, _, _ = _register(client, "p10-other@example.com")
    assert client.get("/api/search?q=trucks", headers=oh).get_json()["total"] == 0
    assert client.post("/api/search/feedback", headers=oh,
                       json={"query": "trucks", "event_id": evt["id"], "relevant": True}).status_code == 404

    # the owner's marks are the precision; undo removes a mark
    assert client.get("/api/search/precision", headers=h).get_json()["precision"] is None
    assert client.post("/api/search/feedback", headers=h,
                       json={"query": "Trucks ", "event_id": evt["id"], "relevant": "yes"}).status_code == 400
    assert client.post("/api/search/feedback", headers=h,
                       json={"query": "Trucks ", "event_id": evt["id"], "relevant": True}).status_code == 200
    again = client.get("/api/search?q=trucks", headers=h).get_json()
    assert again["events"][0]["search_mark"] is True
    other = _vehicle(client, ak, cam, plate=None, label="car", track=2)
    client.post("/api/search/feedback", headers=h, json={"query": "trucks", "event_id": other["id"],
                                                          "relevant": False})
    prec = client.get("/api/search/precision", headers=h).get_json()
    assert (prec["marked"], prec["right"], prec["precision"]) == (2, 1, 0.5)
    client.post("/api/search/feedback", headers=h, json={"query": "trucks", "event_id": other["id"],
                                                          "relevant": None})
    assert client.get("/api/search/precision", headers=h).get_json()["marked"] == 1
    # the old URL now uses the same search
    old = client.get("/api/events/search?q=trucks at main gate", headers=h).get_json()
    assert old["mode"] == "filters" and [e["id"] for e in old["events"]] == [evt["id"]]


# -- plates arriving from the edge --------------------------------------------------------------------------------
def test_plate_text_is_dropped_unless_plate_reading_is_on(client, app):
    h, org_id, uid, site_id, cam, ak = _paired(client, "p10-drop@example.com")
    off = _vehicle(client, ak, cam, plate="TN09AB1234")
    meta = db.session.get(Event, off["id"]).meta_json
    assert "plate_text" not in meta and "plate_norm" not in meta and "plate_confidence" not in meta
    assert meta["plate_dropped"] == "plate reading is off for this shop"
    cfg = client.get("/api/edge/config", headers=ak).get_json()
    assert cfg["plate_reading"] is False

    # only the owner switches it on, and it is audit-logged
    mh, _ = _token_for(org_id, "manager", "p10-mgr@example.com")
    assert client.put("/api/vehicles/settings", headers=mh, json={"plate_reading_enabled": True}).status_code == 403
    assert client.put("/api/vehicles/settings", headers=h, json={"plate_reading_enabled": "yes"}).status_code == 400
    assert client.put("/api/vehicles/settings", headers=h, json={"plate_reading_enabled": True}).status_code == 200
    assert AuditLog.query.filter_by(organization_id=org_id, action="PLATE_READING_SET", detail="on").count() == 1
    assert client.get("/api/edge/config", headers=ak).get_json()["plate_reading"] is True
    on = _vehicle(client, ak, cam, plate="TNO9AB1Z34", track=2)
    meta = db.session.get(Event, on["id"]).meta_json
    assert (meta["plate_norm"], meta["plate_repaired"], meta["plate_raw"]) == ("TN09AB1234", True, "TNO9AB1Z34")
    assert "plate_text" not in meta


def test_watch_list_match_raises_its_own_event_through_the_rules(client, app):
    h, org_id, uid, site_id, cam, ak = _paired(client, "p10-watch@example.com")
    db.session.get(Organization, org_id).plate_reading_enabled = True
    db.session.commit()
    mh, _ = _token_for(org_id, "manager", "p10-w-mgr@example.com")
    ih, _ = _token_for(org_id, "installer", "p10-w-inst@example.com")
    assert client.post("/api/vehicles/lists", headers=ih, json={"plate": "KA01MN0007"}).status_code == 403
    assert client.post("/api/vehicles/lists", headers=mh, json={"plate": "x"}).status_code == 400
    assert client.post("/api/vehicles/lists", headers=mh, json={"plate": "KA01MN0007", "list_type": "ban"}
                       ).status_code == 400
    w = client.post("/api/vehicles/lists", headers=mh, json={"plate": "ka 01 mn 0007", "list_type": "watch",
                                                             "label": "Unpaid supplier"})
    assert w.status_code == 201 and w.get_json()["entry"]["plate"] == "KA01MN0007"
    assert client.post("/api/vehicles/lists", headers=h, json={"plate": "KA01MN0007"}).status_code == 409
    assert client.post("/api/vehicles/lists", headers=h, json={"plate": "TN09AB1234", "list_type": "known",
                                                             "label": "Our van"}).status_code == 201
    assert AuditLog.query.filter_by(organization_id=org_id, action="VEHICLE_LIST_ADD").count() == 2

    known = _vehicle(client, ak, cam, plate="TN09AB1234")
    assert Event.query.filter_by(organization_id=org_id, type=vehicles.WATCH_EVENT).count() == 0
    assert db.session.get(Event, known["id"]).meta_json["vehicle_list"]["list_type"] == "known"

    seen = _vehicle(client, ak, cam, plate="KA01MN00O7", track=2)  # O for 0: still the watch-listed plate
    watch = Event.query.filter_by(organization_id=org_id, type=vehicles.WATCH_EVENT).all()
    assert len(watch) == 1 and watch[0].severity == "high"
    assert watch[0].meta_json["source_event_id"] == seen["id"] and watch[0].meta_json["watch_label"] == \
        "Unpaid supplier"
    # it went through the owner's rules like any alert (the default rule; no channel set up, so held back)
    rows = AlertDelivery.query.filter_by(event_id=watch[0].id).all()
    assert rows and all(r.rule_name == alerts.DEFAULT_RULE_NAME for r in rows)

    entry = VehicleListEntry.query.filter_by(organization_id=org_id, plate="KA01MN0007").first()
    assert client.delete(f"/api/vehicles/lists/{entry.id}", headers=h).status_code == 200
    assert client.delete(f"/api/vehicles/lists/{entry.id}", headers=h).status_code == 404
    _vehicle(client, ak, cam, plate="KA01MN0007", track=3)
    assert Event.query.filter_by(organization_id=org_id, type=vehicles.WATCH_EVENT).count() == 1


def test_vehicle_visits_overview(client, app):
    h, org_id, uid, site_id, cam, ak = _paired(client, "p10-visits@example.com")
    db.session.get(Organization, org_id).plate_reading_enabled = True
    db.session.commit()
    t0 = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=2)
    _vehicle(client, ak, cam, plate="TN09AB1234", when=t0, track=1)
    _vehicle(client, ak, cam, plate="TN09AB1234", when=t0 + timedelta(seconds=20), track=1)  # same visit
    _vehicle(client, ak, cam, plate=None, label="motorcycle", when=t0 + timedelta(minutes=10), track=2)
    client.post("/api/edge/events", headers=ak, json={
        "camera_id": cam.id, "type": "vehicle_gate_dwell", "severity": "medium",
        "occurred_at": (t0 + timedelta(minutes=3)).replace(tzinfo=timezone.utc).isoformat(),
        "meta_json": {"label": "truck", "track_id": 1, "dwell_seconds": 185.0, "source": "edge_onnx"}})
    ih, _ = _token_for(org_id, "installer", "p10-v-inst@example.com")
    assert client.get("/api/vehicles", headers=ih).status_code == 403
    assert client.get("/api/vehicles?start=yesterday", headers=h).status_code == 400
    data = client.get("/api/vehicles", headers=h).get_json()
    assert data["total"] == 2 and data["plates_read"] == 1 and data["not_read"] == 1
    assert data["by_kind"] == {"truck": 1, "motorcycle": 1}
    truck = next(v for v in data["visits"] if v["kind"] == "truck")
    assert truck["sightings"] == 2 and truck["dwell_seconds"] == 185.0 and truck["plate_display"] == "TN 09 AB 1234"
    assert data["plate_reader_installed"] is False and data["plate_reading_enabled"] is True


# -- gate register with plates ------------------------------------------------------------------------------------
def test_gate_register_matches_by_plate_first_and_flags_a_different_plate(client, app):
    h, org_id, uid, site_id, cam, ak = _paired(client, "p10-gate@example.com")
    db.session.get(Organization, org_id).plate_reading_enabled = True
    db.session.commit()
    t0 = datetime(2026, 12, 20, 6, 0)
    # camera: TN09AB1234 at 06:00, KA01MN0007 at 06:30
    _vehicle(client, ak, cam, plate="TN09AB1234", when=t0, track=1)
    _vehicle(client, ak, cam, plate="KA01MN0007", when=t0 + timedelta(minutes=30), track=2)
    # register: TN09AB1234 written 12 minutes late (beyond the 5-minute time tolerance, within 3x for a plate)
    # and a third vehicle KL07CD5555 written at 06:31, next to the camera's KA01MN0007
    db.session.add_all([
        GateRegisterEntry(organization_id=org_id, site_id=site_id, occurred_at=t0 + timedelta(minutes=12),
                          vehicle="TN 09 AB 1234"),
        GateRegisterEntry(organization_id=org_id, site_id=site_id, occurred_at=t0 + timedelta(minutes=31),
                          vehicle="KL07CD5555"),
    ])
    db.session.commit()
    entries = GateRegisterEntry.query.filter_by(organization_id=org_id).order_by(GateRegisterEntry.occurred_at).all()
    res = xc.reconcile_gate(org_id, [cam], entries, t0 - timedelta(hours=1), t0 + timedelta(hours=1), 300, 60)
    assert res["matched"] == 2 and res["matched_by_plate"] == 1
    assert [i["rule"] for i in res["items"]] == ["register_plate_differs"]
    assert "KL 07 CD 5555" in res["items"][0]["reasons"][0] and "KA 01 MN 0007" in res["items"][0]["reasons"][0]
    assert "Plate reads can be wrong" in res["items"][0]["reasons"][0]


# -- assistant ----------------------------------------------------------------------------------------------------
def test_assistant_search_answers_from_the_search_tool(client, app):
    h, org_id, uid, site_id, cam, ak = _paired(client, "p10-asst@example.com")
    db.session.get(Organization, org_id).plate_reading_enabled = True
    db.session.commit()
    _vehicle(client, ak, cam, plate="TN09AB1234")
    _vehicle(client, ak, cam, plate=None, label="car", track=2)
    ctx = Ctx(org_id=org_id, user_id=uid)
    out = engine.answer(ctx, "find trucks at the main gate")
    assert out["intent"] == "search" and out["answer"].startswith("1 event matched")
    assert any(s["href"].startswith("/events?q=") for s in out["extra_sources"])
    unclear = engine.answer(ctx, "find purple elephants")
    assert unclear["intent"] == "search" and "could not turn that into a search" in unclear["answer"]
    _, inst_id = _token_for(org_id, "installer", "p10-a-inst@example.com")
    denied = engine.answer(Ctx(org_id=org_id, user_id=inst_id), "find plate TN09AB1234")
    assert "owner or a manager" in denied["answer"]
    # an accusation is still refused before any search
    assert engine.answer(ctx, "find the thief who came in a truck")["intent"] != "search"
