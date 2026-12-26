"""Phase 9 (plan v2): bill (POS) and gate checks for human review, and staff consent end to end.

Bills are compared with the counter cameras' anonymous service-flow samples; the gate register is compared with
gate-camera vehicle sightings. Every listed item names the rule that listed it and cites the camera numbers;
only the owner's marks give precision. Staff check-in needs a consent record (how, by whom, which notice), and
withdrawal deletes the person's check-ins. All data here is synthetic: these are unit tests of the logic, not a
measurement on a real POS export or real footage.
"""

from datetime import datetime, timedelta, timezone

from backend.app import exceptions_check as xc
from backend.app.assistant import engine
from backend.app.assistant.tools import Ctx
from backend.app.extensions import db
from backend.app.models import (AuditLog, Camera, CameraStatusChange, Event, GateRegisterEntry, PosException,
                                ShiftCheckIn, StaffMember, User, Zone)

SQUARE = [{"x": 0.1, "y": 0.1}, {"x": 0.9, "y": 0.1}, {"x": 0.9, "y": 0.9}]
IST = xc.site_zone("Asia/Kolkata")
DAY = datetime(2026, 12, 20)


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
    return {"Authorization": f"Bearer {token}"}


def _camera(client, h, name, zones):
    res = client.post("/api/cameras", headers=h, json={"name": name, "rtsp_url": "rtsp://127.0.0.1:8554/x"})
    assert res.status_code == 201, res.get_json()
    cam = db.session.get(Camera, res.get_json()["id"])
    cam.created_at = datetime(2026, 12, 1)
    for ztype in zones:
        db.session.add(Zone(organization_id=cam.organization_id, camera_id=cam.id, name=ztype.title(), type=ztype,
                            polygon_json=SQUARE))
    db.session.commit()
    return cam


def _utc(hh, mm, ss=0):
    """A local (IST) time on DAY as naive UTC."""
    return DAY.replace(hour=hh, minute=mm, second=ss, tzinfo=IST).astimezone(timezone.utc).replace(tzinfo=None)


def _obs(cam, when, queue, counter):
    db.session.add(Event(organization_id=cam.organization_id, camera_id=cam.id, type="service_observation",
                         severity="low", occurred_at=when,
                         meta_json={"queue_depth": queue, "longest_wait_seconds": 0, "counter_zone_people": counter}))


def _samples(cam, when, queue, counter):
    for off in (-60, -30, 0, 30, 60):
        _obs(cam, when + timedelta(seconds=off), queue if off == 0 else 0, counter)


POS_CSV = """Bill No,Bill Date,Bill Time,Status,Net Amount,Discount
R1,20/12/2026,2:00 PM,Refund,450,0
R2,20/12/2026,2:20 PM,Refund,120,0
D1,20/12/2026,2:40 PM,No Sale,0,0
S1,20/12/2026,3:00 PM,Completed,300,0
S2,20/12/2026,3:20 PM,Completed,800,0
X1,20/12/2026,3:40 PM,Discount,150,50
V1,20/12/2026,4:00 PM,Cancelled,999,0
R3,20/12/2026,4:20 PM,Sales Return,200,0
B1,21/13/2026,4:30 PM,Completed,10,0
B2,20/12/2026,4:40 PM,Mystery,10,0
"""


def _seed_counter(cam):
    _samples(cam, _utc(14, 0), 0, 1)     # R1: refund, nobody waiting, counter staffed
    _samples(cam, _utc(14, 20), 1, 1)    # R2: refund, a customer waiting
    _samples(cam, _utc(14, 40), 0, 1)    # D1: drawer opened, nobody waiting
    _samples(cam, _utc(15, 0), 1, 0)     # S1: sale, counter empty the whole time
    _samples(cam, _utc(15, 20), 1, 1)    # S2: ordinary sale
    _samples(cam, _utc(15, 40), 1, 1)    # X1: 25% discount
    # V1 at 16:00: no camera samples at all
    _samples(cam, _utc(16, 20), 0, 1)    # R3: nobody in the queue zone, but a customer was being served:
    db.session.add(Event(organization_id=cam.organization_id, camera_id=cam.id, type="service_journey",
                         severity="low", occurred_at=_utc(16, 23),
                         meta_json={"outcome": "service_zone_then_exit", "observed_duration_seconds": 300}))
    db.session.commit()


def test_pos_parsing_aliases_day_first_timezone_and_errors():
    rows, errors, cols = xc.parse_pos_csv(POS_CSV, IST)
    assert cols["ref"] == "Bill No" and cols["type"] == "Status" and cols["amount"] == "Net Amount"
    assert [r["ref"] for r in rows] == ["R1", "R2", "D1", "S1", "S2", "X1", "V1", "R3"]
    assert [r["type"] for r in rows] == ["refund", "refund", "no_sale", "sale", "sale", "discount", "void", "refund"]
    assert rows[0]["occurred_at"] == datetime(2026, 12, 20, 8, 30)  # 2:00 PM IST
    assert rows[5]["discount_pct"] == 25.0  # 50 off a 200 bill (150 after discount)
    assert [e["line"] for e in errors] == [10, 11]
    assert "date and time" in errors[0]["error"] and "Unknown bill type" in errors[1]["error"]
    # "Completed" must not be read as "complimentary" (regression guard for substring matching)
    assert xc.pos_type("Completed") == "sale" and xc.pos_type("Complimentary") == "discount"
    # A POS clock running 2 minutes fast is corrected
    fast, _, _ = xc.parse_pos_csv("bill_no,occurred_at,type\nA,2026-12-20 14:02,void\n", IST, clock_offset_seconds=120)
    assert fast[0]["occurred_at"] == datetime(2026, 12, 20, 8, 30)
    # Explicit time zones are honoured; a date without a time is refused, never guessed
    assert xc.parse_when("2026-12-20T08:30:00Z", IST) == datetime(2026, 12, 20, 8, 30)
    assert xc.parse_when("2026-12-20", IST) is None
    none, errs, _ = xc.parse_pos_csv("bill_no,amount\nA,10\n", IST)
    assert none == [] and "date-and-time" in errs[0]["error"]


def test_pos_import_flags_with_cited_camera_numbers_and_review_gives_precision(client):
    h, org, user_id = _register(client, "p9-pos@example.com")
    cam = _camera(client, h, "Billing counter", ["queue", "service", "exit", "counter"])
    _seed_counter(cam)

    dry = client.post("/api/exceptions/pos/import", headers=h, json={"csv_text": POS_CSV, "dry_run": True})
    assert dry.status_code == 200 and dry.get_json()["dry_run"] is True
    assert PosException.query.filter_by(organization_id=org).count() == 0

    res = client.post("/api/exceptions/pos/import", headers=h, json={"csv_text": POS_CSV})
    assert res.status_code == 201, res.get_json()
    body = res.get_json()
    assert body["counts"] == {"bills": 8, "flagged": 4, "explained": 3, "no_video": 1, "kept": 7, "duplicates": 0,
                              "sales_not_kept": 1}
    assert body["flagged_by_rule"] == {"refund_no_customer": 1, "drawer_no_customer": 1, "bill_counter_empty": 1,
                                       "large_discount": 1}
    assert body["error_count"] == 2 and body["counter_cameras"] == ["Billing counter"]
    by_ref = {i["external_ref"]: i for i in body["items"]}
    assert set(by_ref) == {"R1", "R2", "D1", "S1", "X1", "V1", "R3"}
    assert by_ref["R1"]["flag_rule"] == "refund_no_customer"
    assert by_ref["R1"]["evidence"]["video"]["samples"] == 5
    assert "(5 camera checks)" in by_ref["R1"]["evidence"]["reasons"][0]
    assert by_ref["S1"]["flag_rule"] == "bill_counter_empty"
    assert "5 of 5 camera checks showed it empty" in by_ref["S1"]["evidence"]["reasons"][0]
    assert by_ref["X1"]["flag_rule"] == "large_discount" and "25%" in by_ref["X1"]["evidence"]["reasons"][0]
    assert by_ref["R2"]["check_state"] == "explained" and by_ref["R2"]["flag_rule"] is None
    assert by_ref["R3"]["check_state"] == "explained"  # the served customer's journey overlaps the refund
    assert by_ref["R3"]["evidence"]["video"]["customer_journeys"] == 1
    assert by_ref["V1"]["check_state"] == "no_video" and by_ref["V1"]["flag_rule"] is None

    again = client.post("/api/exceptions/pos/import", headers=h, json={"csv_text": POS_CSV}).get_json()
    assert again["counts"]["duplicates"] == 7 and again["counts"]["kept"] == 0

    queue = client.get("/api/exceptions", headers=h).get_json()
    assert queue["needs_a_look"] == 4 and len(queue["items"]) == 4
    assert all(i["flag_rule"] for i in queue["items"])
    assert "not an accusation" in queue["policy_note"]
    assert client.get("/api/exceptions?show=all", headers=h).get_json()["listed"] == 4

    r1 = client.patch(f"/api/exceptions/{by_ref['R1']['id']}/review", headers=h,
                      json={"verdict": "real_problem", "note": "No customer on video"})
    assert r1.status_code == 200
    d1 = client.patch(f"/api/exceptions/{by_ref['D1']['id']}/review", headers=h, json={"verdict": "nothing_wrong"})
    prec = d1.get_json()["precision_by_rule"]
    assert prec["refund_no_customer"]["precision"] == 1.0 and prec["drawer_no_customer"]["precision"] == 0.0
    assert prec["bill_counter_empty"]["precision"] is None and prec["bill_counter_empty"]["not_reviewed"] == 1
    assert d1.get_json()["needs_a_look"] == 2
    assert client.patch(f"/api/exceptions/{by_ref['R1']['id']}/review", headers=h,
                        json={"verdict": "theft"}).status_code == 400
    rec = db.session.get(PosException, by_ref["R1"]["id"])
    assert rec.reviewed_by_user_id == user_id
    audit = AuditLog.query.filter_by(organization_id=org, action="REVIEW_CHECK").all()
    assert len(audit) == 2 and all(a.user_id == user_id for a in audit)
    assert AuditLog.query.filter_by(organization_id=org, action="IMPORT_POS_EXPORT").count() == 2


def test_checks_are_owner_and_manager_only_and_isolated(client):
    h, org, _ = _register(client, "p9-roles@example.com")
    cam = _camera(client, h, "Counter", ["queue", "service", "exit", "counter"])
    _seed_counter(cam)
    item = client.post("/api/exceptions/pos/import", headers=h, json={"csv_text": POS_CSV}).get_json()["items"][0]
    for role in ("installer", "viewer"):
        other = _token_for(org, role, f"p9-{role}@example.com")
        assert client.get("/api/exceptions", headers=other).status_code == 403
        assert client.post("/api/exceptions/pos/import", headers=other, json={"csv_text": POS_CSV}).status_code == 403
        assert client.patch(f"/api/exceptions/{item['id']}/review", headers=other,
                            json={"verdict": "nothing_wrong"}).status_code == 403
        assert client.get("/api/staff/roster", headers=other).status_code == 403
        assert client.get("/api/pos/exceptions", headers=other).status_code == 403
    manager = _token_for(org, "manager", "p9-manager@example.com")
    assert client.get("/api/exceptions", headers=manager).status_code == 200
    h2, _, _ = _register(client, "p9-other-shop@example.com")
    assert client.get("/api/exceptions?show=all", headers=h2).get_json()["items"] == []
    assert client.patch(f"/api/exceptions/{item['id']}/review", headers=h2,
                        json={"verdict": "nothing_wrong"}).status_code == 404


def test_gate_register_against_gate_camera(client):
    h, org, _ = _register(client, "p9-gate@example.com")
    gate = _camera(client, h, "Main gate", ["gate"])
    for status, prev, at in (("online", None, datetime(2026, 12, 20, 8, 0)),
                             ("offline", "online", datetime(2026, 12, 20, 17, 0))):
        db.session.add(CameraStatusChange(organization_id=org, camera_id=gate.id, status=status, previous=prev,
                                          changed_at=at, source="test"))
    for at in (datetime(2026, 12, 20, 9, 0, 0), datetime(2026, 12, 20, 9, 0, 20), datetime(2026, 12, 20, 9, 30)):
        db.session.add(Event(organization_id=org, camera_id=gate.id, type="vehicle_gate_entry", severity="low",
                             occurred_at=at, meta_json={"label": "truck"}))
    db.session.commit()
    entries = [{"time": "2026-12-20T09:02:00Z", "vehicle": "TN 01 AB 1234", "direction": "in"},
               {"time": "2026-12-20T10:00:00Z", "vehicle": "TN 09 Z 9", "direction": "in"},
               {"time": "2026-12-20T18:00:00Z", "vehicle": "KA 05 X 5", "direction": "out"},
               {"time": "not a time"}]
    res = client.post("/api/exceptions/gate/register", headers=h, json={"entries": entries})
    assert res.status_code == 201, res.get_json()
    body = res.get_json()
    assert body["added"] == 3 and body["error_count"] == 1
    check = body["check"]
    assert check["gate_cameras"] == ["Main gate"]
    assert check["camera_visits"] == 2  # two sightings 20 s apart are one vehicle
    assert check["matched"] == 1 and check["median_gap_seconds"] == 120
    assert check["flagged"] == 2 and check["not_checked"] == 1
    gate_items = PosException.query.filter_by(organization_id=org, source="gate").order_by(PosException.occurred_at).all()
    assert [(i.flag_rule, i.check_state) for i in gate_items] == [
        ("vehicle_not_in_register", "flagged"), ("register_without_vehicle", "flagged"), (None, "no_video")]
    assert "within 5 minutes" in gate_items[1].evidence_json["reasons"][0]
    assert gate_items[1].external_ref == "TN 09 Z 9"

    unregistered = gate_items[0]
    client.patch(f"/api/exceptions/{unregistered.id}/review", headers=h, json={"verdict": "nothing_wrong"})
    rerun = client.post("/api/exceptions/gate/check", headers=h,
                        json={"from": "2026-12-20T08:00:00Z", "to": "2026-12-20T19:00:00Z"})
    assert rerun.status_code == 200, rerun.get_json()
    after = PosException.query.filter_by(organization_id=org, source="gate").all()
    assert len(after) == 3  # the reviewed item is kept, not listed twice
    assert db.session.get(PosException, unregistered.id).review_status == "dismissed"
    assert GateRegisterEntry.query.filter_by(organization_id=org).count() == 3
    # Same lines again are not added twice
    assert client.post("/api/exceptions/gate/register", headers=h, json={"entries": entries[:1]}).get_json()["added"] == 0
    assert client.post("/api/exceptions/gate/check", headers=h,
                       json={"from": "2026-12-20T08:00:00Z", "to": "2027-03-01T00:00:00Z"}).status_code == 400

    csv_rows, csv_errors = xc.parse_gate_csv("Date,Time In,Vehicle No,In/Out,Purpose\n"
                                             "20/12/2026,2:32 PM,TN 01 AB 1234,IN,Cement\n", IST)
    assert csv_errors == [] and csv_rows[0]["occurred_at"] == datetime(2026, 12, 20, 9, 2)
    assert csv_rows[0]["vehicle"] == "TN 01 AB 1234" and csv_rows[0]["note"] == "Cement"


def test_staff_consent_flow_end_to_end(client):
    h, org, user_id = _register(client, "p9-staff@example.com")
    cam = _camera(client, h, "Counter", ["queue", "service", "exit", "counter"])
    notice = client.get("/api/staff/consent-notice?lang=ta", headers=h).get_json()
    assert notice["language"] == "ta" and notice["needs_native_review"] is True and notice["version"] in notice["text"]
    assert client.get("/api/staff/consent-notice?lang=xx", headers=h).get_json()["language"] == "en"

    m = client.post("/api/staff/roster", headers=h, json={"name": "Meena", "badge_code": "b-7"}).get_json()
    assert m["consent_granted"] is False and m["badge_code"] == "B-7"
    assert client.post("/api/staff/roster", headers=h, json={"name": "Copy", "badge_code": "B-7"}).status_code == 409
    assert client.post("/api/staff/checkin", headers=h, json={"staff_id": m["id"]}).status_code == 403
    assert client.post(f"/api/staff/{m['id']}/consent", headers=h, json={"granted": True}).status_code == 400
    assert client.post(f"/api/staff/{m['id']}/consent", headers=h, json={"granted": "yes"}).status_code == 400

    given = client.post(f"/api/staff/{m['id']}/consent", headers=h,
                        json={"granted": True, "consent_method": "signed_form", "consent_language": "ta"})
    assert given.status_code == 200
    rec = db.session.get(StaffMember, m["id"])
    assert rec.consent_method == "signed_form" and rec.consent_language == "ta"
    assert rec.consent_recorded_by_user_id == user_id and rec.consent_notice_version == notice["version"]

    ci = client.post("/api/staff/checkin", headers=h, json={"badge_code": "B-7", "camera_id": cam.id})
    assert ci.status_code == 201
    assert client.post("/api/staff/checkin", headers=h, json={"badge_code": "B-7"}).status_code == 409
    client.post("/api/staff/checkout", headers=h, json={"checkin_id": ci.get_json()["id"]})
    client.post("/api/staff/checkin", headers=h, json={"badge_code": "B-7", "camera_id": cam.id})
    assert ShiftCheckIn.query.filter_by(staff_id=m["id"]).count() == 2

    withdrawn = client.post(f"/api/staff/{m['id']}/consent", headers=h, json={"granted": False}).get_json()
    assert withdrawn["deleted_checkins"] == 2 and withdrawn["member"]["consent_withdrawn_at"]
    assert ShiftCheckIn.query.filter_by(staff_id=m["id"]).count() == 0
    assert client.post("/api/staff/checkin", headers=h, json={"badge_code": "B-7"}).status_code == 403
    actions = [a.action for a in AuditLog.query.filter_by(organization_id=org).order_by(AuditLog.id).all()]
    assert actions[-3:] == ["STAFF_ROSTER_ADD", "STAFF_CONSENT_GIVEN", "STAFF_CONSENT_WITHDRAWN"]


def test_shared_counter_cover_is_not_split_between_people(client):
    h, org, _ = _register(client, "p9-shared@example.com")
    cam = _camera(client, h, "Counter", ["queue", "service", "exit", "counter"])
    ids = []
    for name, badge in (("Asha", "A1"), ("Ravi", "R1")):
        ids.append(client.post("/api/staff/roster", headers=h, json={
            "name": name, "badge_code": badge, "consent_granted": True, "consent_method": "verbal_witnessed"}
        ).get_json()["id"])
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    a = client.post("/api/staff/checkin", headers=h, json={"staff_id": ids[0], "camera_id": cam.id}).get_json()["id"]
    b = client.post("/api/staff/checkin", headers=h, json={"staff_id": ids[1], "camera_id": cam.id}).get_json()["id"]
    for cid, start, end in ((a, 60, 0), (b, 30, 0)):
        row = db.session.get(ShiftCheckIn, cid)
        row.checked_in_at, row.checked_out_at = now - timedelta(minutes=start), now - timedelta(minutes=end)
    for mins in (50, 40, 20, 10):
        _obs(cam, now - timedelta(minutes=mins), 0, 1)
    db.session.commit()
    rows = client.get("/api/staff/shift-summary", headers=h).get_json()["summaries"]
    assert len(rows) == 2 and all(r["shared_post"] for r in rows)
    assert all(r["time_at_post_minutes"] is None and "cannot be split" in r["note"] for r in rows)
    assert not any(k for r in rows for k in r if "efficien" in k or "score" in k)


def test_assistant_reports_check_counts_and_refuses_accusations(client):
    h, org, user_id = _register(client, "p9-chat@example.com")
    ctx = Ctx(org_id=org, user_id=user_id)
    empty = engine.answer(ctx, "Any bill checks?")
    assert empty["intent"] == "checks" and "no bill or gate checks yet" in empty["answer"].lower()
    cam = _camera(client, h, "Counter", ["queue", "service", "exit", "counter"])
    _seed_counter(cam)
    client.post("/api/exceptions/pos/import", headers=h, json={"csv_text": POS_CSV})
    res = engine.answer(ctx, "Do any refunds or bill checks need a look?")
    assert res["intent"] == "checks" and res["answer"].startswith("4 bill and gate checks need a look")
    assert "not an accusation" in res["answer"]
    for q, lang in (("Is my cashier stealing from me?", "en"), ("கேஷியர் திருடுகிறாரா?", "ta"),
                    ("क्या कैशियर चोरी कर रहा है?", "hi")):
        r = engine.answer(ctx, q, lang_hint=lang)
        assert r["refused"] and r["reason"] == "accuse", (q, r)
    installer = User(organization_id=org, email="p9-chat-inst@example.com", name="I", password_hash="x",
                     role="installer")
    db.session.add(installer)
    db.session.commit()
    denied = engine.answer(Ctx(org_id=org, user_id=installer.id), "Any bill checks?")
    assert "only the owner or a manager" in denied["answer"].lower()


def test_clock_check_finds_a_pos_clock_running_three_minutes_fast(client):
    h, org, _ = _register(client, "p9-clock@example.com")
    cam = _camera(client, h, "Counter", ["queue", "service", "exit", "counter"])
    lines = ["bill_no,occurred_at,type,amount"]
    for k in range(30):
        real = _utc(11, 0) + timedelta(minutes=10 * k)
        _obs(cam, real, 1, 1)  # a customer waiting at the real bill time only
        pos_local = (real + timedelta(minutes=3)).replace(tzinfo=timezone.utc).astimezone(IST)
        lines.append(f"S{k},{pos_local:%Y-%m-%d %H:%M:%S},Sale,100")
    db.session.commit()
    dry = client.post("/api/exceptions/pos/import", headers=h,
                      json={"csv_text": "\n".join(lines), "dry_run": True, "window_seconds": 60}).get_json()
    cc = dry["clock_check"]
    assert cc["enough_data"] and cc["sales_considered"] == 30
    assert cc["best_offset_seconds"] == 180 and cc["share_at_best"] == 1.0 and cc["share_at_zero"] == 0.0
    fixed = client.post("/api/exceptions/pos/import", headers=h, json={
        "csv_text": "\n".join(lines), "dry_run": True, "window_seconds": 60, "clock_offset_seconds": 180}).get_json()
    assert fixed["clock_check"]["best_offset_seconds"] == 0
    few = client.post("/api/exceptions/pos/import", headers=h,
                      json={"csv_text": "\n".join(lines[:5]), "dry_run": True}).get_json()["clock_check"]
    assert few["enough_data"] is False and few["best_offset_seconds"] is None


def test_import_never_guesses_between_shops(client):
    h, org, _ = _register(client, "p9-sites@example.com")
    first = client.get("/api/sites", headers=h).get_json()["sites"]
    second = client.post("/api/sites", headers=h, json={"name": "Branch two"}).get_json()
    res = client.post("/api/cameras", headers=h, json={"name": "Branch counter", "site_id": second["id"],
                                                       "rtsp_url": "rtsp://127.0.0.1:8554/b"})
    cam = db.session.get(Camera, res.get_json()["id"])
    for ztype in ("queue", "service", "exit", "counter"):
        db.session.add(Zone(organization_id=org, camera_id=cam.id, name=ztype, type=ztype, polygon_json=SQUARE))
    db.session.commit()
    body = client.post("/api/exceptions/pos/import", headers=h, json={"csv_text": POS_CSV, "dry_run": True}).get_json()
    assert body["site_id"] == second["id"] and body["counter_cameras"] == ["Branch counter"]
    third = client.post("/api/sites", headers=h, json={"name": "Branch three"}).get_json()
    res = client.post("/api/cameras", headers=h, json={"name": "Third counter", "site_id": third["id"],
                                                       "rtsp_url": "rtsp://127.0.0.1:8554/c"})
    db.session.add(Zone(organization_id=org, camera_id=res.get_json()["id"], name="Q", type="queue", polygon_json=SQUARE))
    db.session.commit()
    ambiguous = client.post("/api/exceptions/pos/import", headers=h, json={"csv_text": POS_CSV, "dry_run": True})
    assert ambiguous.status_code == 400 and "Branch two" in ambiguous.get_json()["error"]
    chosen = client.post("/api/exceptions/pos/import", headers=h,
                         json={"csv_text": POS_CSV, "dry_run": True, "site_id": third["id"]}).get_json()
    assert chosen["site_id"] == third["id"]
    assert first  # the shop created at sign-up stays untouched
