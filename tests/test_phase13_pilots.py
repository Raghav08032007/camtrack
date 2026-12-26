"""Phase 13 pilots: enrolment with consent, use recorded only during a pilot, a scorecard whose numbers match
hand-computed values, weekly check-ins, an anonymised report with a checksum, and promotion decisions from several
shops' reports (edge_core/pilot.py, scripts/pilot_promotion.py)."""

from __future__ import annotations

import copy
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash

from backend.app import pilot as pilot_mod
from backend.app.extensions import db
from backend.app.models import (
    AlertDelivery,
    AuditLog,
    Camera,
    CameraStatusChange,
    Event,
    Organization,
    PilotActivity,
    PilotCheckin,
    PilotEnrollment,
    User,
)
from edge_core import pilot as P
from edge_core.accuracy import wilson_interval

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import pilot_promotion  # noqa: E402

PASSWORD = "password123"


def _owner(client, email, name="Pilot Shop"):
    r = client.post("/api/auth/register", json={"organization_name": name, "name": "Owner", "email": email,
                                                 "password": PASSWORD}).get_json()
    return r, {"Authorization": f"Bearer {r['access_token']}"}


def _member(client, org_id, email, role):
    db.session.add(User(organization_id=org_id, email=email, name=role.title(), role=role,
                        password_hash=generate_password_hash(PASSWORD)))
    db.session.commit()
    tok = client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).get_json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def _enroll(client, h, days=14):
    return client.post("/api/pilot/enroll", headers=h, json={"planned_days": days, "consent": True})


def _now():
    return datetime.utcnow()


def _build_shop(client, email, spec, name="Pilot Shop"):
    """A shop whose pilot started spec['days'] ago, with cameras online for known hours and rated alerts.

    spec = {"days": 15, "cameras": [{"name": "Door", "online_hours": 300,
                                    "alerts": {"intrusion": (up, down, unrated)}}], "checkins": [...]}
    """
    reg, h = _owner(client, email, name)
    org_id = reg["user"]["organization_id"]
    pilot_mod._active_cache.clear()
    assert _enroll(client, h, max(14, int(spec["days"]))).status_code == 201
    enr = PilotEnrollment.query.filter_by(organization_id=org_id).one()
    start = _now() - timedelta(days=spec["days"])
    enr.started_at = start
    site = client.post("/api/sites", headers=h, json={"name": "Main"}).get_json()
    for ci, cs in enumerate(spec["cameras"]):
        cam = client.post("/api/cameras", headers=h, json={"site_id": site["id"], "name": cs["name"],
                                                           "rtsp_url": f"rtsp://admin:secretpw@192.168.1.{40 + ci}/s"}).get_json()
        c = db.session.get(Camera, cam["id"])
        c.created_at = start - timedelta(days=2)
        CameraStatusChange.query.filter_by(camera_id=c.id).delete()
        db.session.add(CameraStatusChange(organization_id=org_id, camera_id=c.id, status="online", previous=None,
                                          changed_at=start - timedelta(hours=1), source="test"))
        window_h = spec["days"] * 24
        if cs["online_hours"] < window_h:
            db.session.add(CameraStatusChange(organization_id=org_id, camera_id=c.id, status="offline",
                                              previous="online", source="test",
                                              changed_at=start + timedelta(hours=cs["online_hours"])))
            c.status = "offline"
        else:
            c.status = "online"
        i = 0
        for etype, (up, down, unrated) in cs.get("alerts", {}).items():
            for fb in ["up"] * up + ["down"] * down + [None] * unrated:
                i += 1
                db.session.add(Event(organization_id=org_id, camera_id=c.id, type=etype, severity="high",
                                     occurred_at=start + timedelta(minutes=30 + i), feedback=fb))
    db.session.commit()
    for ck in spec.get("checkins", []):
        assert client.post("/api/pilot/checkin", headers=h, json=ck).status_code == 201
    return reg, h, org_id


# ── enrolment ────────────────────────────────────────────────────────────────────────────────────────────────────
def test_enrolment_needs_consent_a_valid_length_and_the_owner(app, client):
    reg, h = _owner(client, "enrol@example.com")
    org_id = reg["user"]["organization_id"]
    st = client.get("/api/pilot", headers=h).get_json()
    assert st["active"] is None and "no footage" in st["consent_text"] and st["min_days"] == 14

    assert client.post("/api/pilot/enroll", headers=h, json={"planned_days": 14}).status_code == 400
    assert client.post("/api/pilot/enroll", headers=h, json={"planned_days": 14, "consent": "yes"}).status_code == 400
    for bad in (13, 91, "x", None, 14.5):
        r = client.post("/api/pilot/enroll", headers=h, json={"planned_days": bad, "consent": True})
        assert r.status_code == 400, bad
    mgr = _member(client, org_id, "mgr-enrol@example.com", "manager")
    assert _enroll(client, mgr).status_code == 403
    r = _enroll(client, h, 21)
    assert r.status_code == 201
    code = r.get_json()["active"]["shop_code"]
    assert re.fullmatch(r"P-[0-9A-F]{6}", code)
    assert _enroll(client, h).status_code == 409
    assert AuditLog.query.filter_by(organization_id=org_id, action="PILOT_STARTED").count() == 1

    assert client.post("/api/pilot/end", headers=mgr).status_code == 403
    assert client.post("/api/pilot/end", headers=h).status_code == 200
    assert client.post("/api/pilot/end", headers=h).status_code == 409
    st = client.get("/api/pilot", headers=h).get_json()
    assert st["active"] is None and st["history"][0]["ended_at"]
    assert _enroll(client, h).status_code == 201  # a second pilot may start after the first ended


# ── use is recorded only while a pilot is active ─────────────────────────────────────────────────────────────────
def test_use_is_recorded_per_login_day_and_feature_only_during_a_pilot(app, client):
    pilot_mod._active_cache.clear()
    reg, h = _owner(client, "use@example.com")
    org_id = reg["user"]["organization_id"]
    client.get("/api/cameras", headers=h)
    assert PilotActivity.query.count() == 0  # no pilot: nothing recorded

    assert _enroll(client, h).status_code == 201
    for _ in range(3):
        client.get("/api/cameras", headers=h)
    assert client.get("/api/accuracy/live-run", headers=h).status_code == 400  # failed requests are not use
    client.get("/api/privacy/summary", headers=h)
    rows = PilotActivity.query.filter_by(organization_id=org_id).all()
    feats = sorted(r.feature_id for r in rows)
    assert feats.count("camera_connection_wizard") == 1 and "privacy_controls" in feats
    assert "app" not in feats  # /api/accuracy has no feature of its own: only the failed request used it
    assert all(r.user_id == int(reg["user"]["id"]) for r in rows)

    mgr = _member(client, org_id, "use-mgr@example.com", "manager")
    client.get("/api/cameras", headers=mgr)
    assert PilotActivity.query.filter_by(organization_id=org_id, feature_id="camera_connection_wizard").count() == 2

    other, oh = _owner(client, "use-other@example.com", "Other")
    client.get("/api/cameras", headers=oh)
    assert PilotActivity.query.filter_by(organization_id=other["user"]["organization_id"]).count() == 0

    assert client.post("/api/pilot/end", headers=h).status_code == 200
    before = PilotActivity.query.count()
    client.get("/api/reports/period", headers=h)
    assert PilotActivity.query.count() == before  # ended: nothing more


def test_recording_use_never_breaks_a_response(app, client, monkeypatch):
    reg, h = _owner(client, "nobreak@example.com")
    assert _enroll(client, h).status_code == 201

    def boom(*_a, **_k):
        raise RuntimeError("database down")

    monkeypatch.setattr(pilot_mod, "_active_zone", boom)
    r = client.get("/api/cameras", headers=h)
    assert r.status_code == 200


# ── the scorecard's numbers ──────────────────────────────────────────────────────────────────────────────────────
def test_scorecard_numbers_match_hand_computed_values(app, client):
    spec = {"days": 15, "cameras": [
        {"name": "Door", "online_hours": 360, "alerts": {"intrusion": (18, 2, 0), "loitering": (3, 1, 1)}},
        {"name": "Till", "online_hours": 120, "alerts": {"intrusion": (4, 6, 0), "queue_surge": (5, 0, 0)}},
    ]}
    reg, h, org_id = _build_shop(client, "card@example.com", spec)
    cams = {c.name: c for c in Camera.query.filter_by(organization_id=org_id)}
    start = PilotEnrollment.query.filter_by(organization_id=org_id).one().started_at
    # excluded: a notice, a low-severity count, an alert before the pilot started
    db.session.add_all([
        Event(organization_id=org_id, camera_id=cams["Door"].id, type="camera_blurred", severity="medium",
              occurred_at=start + timedelta(hours=2), feedback="down"),
        Event(organization_id=org_id, camera_id=cams["Door"].id, type="line_cross", severity="low",
              occurred_at=start + timedelta(hours=2)),
        Event(organization_id=org_id, camera_id=cams["Door"].id, type="intrusion", severity="high",
              occurred_at=start - timedelta(hours=3), feedback="down"),
        Event(organization_id=org_id, camera_id=cams["Till"].id, type="mystery_type", severity="high",
              occurred_at=start + timedelta(hours=4)),
    ])
    ev = Event.query.filter_by(organization_id=org_id, type="intrusion").first()
    for lat, status in ((2.0, "sent"), (4.0, "sent"), (9.0, "sent"), (None, "failed")):
        db.session.add(AlertDelivery(organization_id=org_id, kind="alert", event_id=ev.id, channel_type="telegram",
                                     status=status, latency_s=lat, created_at=start + timedelta(hours=1)))
    db.session.commit()

    card = client.get("/api/pilot/scorecard", headers=h).get_json()
    zones = card["features"]["zones_and_line_cross"]  # intrusion + loitering
    assert (zones["alerts"], zones["rated_correct"], zones["rated_wrong"], zones["unrated"]) == (35, 25, 9, 1)
    assert zones["precision"] == round(25 / 34, 4)
    door = next(c for c in zones["cameras"] if c["camera"] == "Door")
    till = next(c for c in zones["cameras"] if c["camera"] == "Till")
    assert door["online_hours"] == 360.0 and door["false_alerts_per_day"] == round(3 / 15, 2)
    assert till["online_hours"] == 120.0 and till["false_alerts_per_day"] == round(6 / 5, 2)
    ops = card["features"]["operational_service_monitor"]
    assert (ops["alerts"], ops["precision"]) == (5, 1.0)
    assert card["features"]["unmapped:mystery_type"]["alerts"] == 1
    assert "camera_connection_wizard" not in card["features"]  # notices are not alerts

    assert card["delivery"]["telegram"] == {"sent": 3, "failed": 1, "suppressed": 0, "pending": 0,
                                            "latency_s_p50": 4.0, "latency_s_p95": 9.0, "latency_samples": 3}
    total_h = 15 * 24
    assert card["uptime"]["online_share"] == round((360 + 120) / (2 * total_h), 4)
    assert abs(card["pilot"]["window_days"] - 15) < 0.01
    assert card["setup"]["first_camera_added_to_online_min"] == round(47 * 60.0, 1)  # added 2 days before, online 1 h before


# ── check-ins ────────────────────────────────────────────────────────────────────────────────────────────────────
def test_checkins_are_validated_and_limited_to_managers_and_owners(app, client):
    reg, h = _owner(client, "chk@example.com")
    org_id = reg["user"]["organization_id"]
    ok = {"usefulness": 4, "would_pay": "maybe", "monthly_price_inr": 499, "comment": "Clips helped once"}
    assert client.post("/api/pilot/checkin", headers=h, json=ok).status_code == 409  # no pilot yet
    assert _enroll(client, h).status_code == 201
    for bad in ({**ok, "usefulness": 0}, {**ok, "usefulness": 6}, {**ok, "usefulness": True},
                {**ok, "usefulness": "4"}, {**ok, "would_pay": "sure"}, {**ok, "monthly_price_inr": -1},
                {**ok, "monthly_price_inr": 4.5}, {**ok, "monthly_price_inr": 2_000_000}, {**ok, "comment": 5}):
        assert client.post("/api/pilot/checkin", headers=h, json=bad).status_code == 400, bad
    assert client.post("/api/pilot/checkin", headers=h, json=ok).status_code == 201
    mgr = _member(client, org_id, "chk-mgr@example.com", "manager")
    assert client.post("/api/pilot/checkin", headers=mgr, json={"usefulness": 2, "would_pay": "no"}).status_code == 201
    inst = _member(client, org_id, "chk-inst@example.com", "installer")
    assert client.post("/api/pilot/checkin", headers=inst, json=ok).status_code == 403
    assert client.get("/api/pilot/scorecard", headers=inst).status_code == 403
    rows = PilotCheckin.query.filter_by(organization_id=org_id).order_by(PilotCheckin.id).all()
    assert [(r.usefulness, r.would_pay, r.monthly_price_inr) for r in rows] == [(4, "maybe", 499), (2, "no", None)]


# ── the anonymised report ────────────────────────────────────────────────────────────────────────────────────────
def test_report_is_anonymised_checksummed_owner_only_and_audited(app, client):
    spec = {"days": 14, "cameras": [{"name": "Back Door Cam", "online_hours": 336, "alerts": {"intrusion": (9, 1, 0)}}],
            "checkins": [{"usefulness": 5, "would_pay": "yes", "monthly_price_inr": 799,
                          "comment": "Call me on 98xxxx about it"}]}
    reg, h, org_id = _build_shop(client, "anon-owner@example.com", spec, name="Sharma General Store")
    mgr = _member(client, org_id, "anon-mgr@example.com", "manager")
    assert client.get("/api/pilot/report", headers=mgr).status_code == 403

    rep = client.get("/api/pilot/report", headers=h).get_json()
    text = json.dumps(rep)
    for secret in ("Sharma", "Back Door", "anon-owner", "@example.com", "rtsp", "192.168", "secretpw", "Call me"):
        assert secret not in text, secret
    assert rep["schema"] == P.REPORT_SCHEMA and rep["comments_included"] is False
    assert rep["features"]["zones_and_line_cross"]["cameras"][0]["camera"] == "Camera 1"
    assert P.validate_report(rep) == []

    with_c = client.get("/api/pilot/report?include_comments=1", headers=h).get_json()
    assert with_c["checkins"][0]["comment"] == "Call me on 98xxxx about it" and P.validate_report(with_c) == []

    tampered = copy.deepcopy(rep)
    tampered["features"]["zones_and_line_cross"]["rated_wrong"] = 0
    assert any("checksum" in p for p in P.validate_report(tampered))
    assert AuditLog.query.filter_by(organization_id=org_id, action="PILOT_REPORT_DOWNLOADED").count() == 2


def test_another_shop_never_sees_this_shops_pilot(app, client):
    _build_shop(client, "iso-a@example.com", {"days": 14, "cameras": [
        {"name": "A", "online_hours": 336, "alerts": {"intrusion": (5, 5, 0)}}]})
    _, hb = _owner(client, "iso-b@example.com", "Shop B")
    assert client.get("/api/pilot/scorecard", headers=hb).status_code == 404
    assert client.get("/api/pilot/report", headers=hb).status_code == 404
    assert client.get("/api/pilot", headers=hb).get_json()["history"] == []
    assert client.post("/api/pilot/end", headers=hb).status_code == 409


def test_pilot_records_are_in_the_data_copy_and_deleted_with_the_account(app, client):
    reg, h, org_id = _build_shop(client, "priv@example.com", {"days": 14, "cameras": [
        {"name": "A", "online_hours": 336, "alerts": {}}], "checkins": [{"usefulness": 3, "would_pay": "no"}]})
    client.get("/api/cameras", headers=h)
    tables = client.get("/api/privacy/export", headers=h).get_json()["tables"]
    assert len(tables["pilot_enrollments"]) == 1 and len(tables["pilot_checkins"]) == 1
    assert len(tables["pilot_activity"]) >= 1
    r = client.post("/api/privacy/close-account", headers=h,
                    json={"confirm_name": "Pilot Shop", "password": PASSWORD})
    assert r.status_code == 200, r.get_json()
    for model in (PilotEnrollment, PilotCheckin, PilotActivity):
        assert model.query.filter_by(organization_id=org_id).count() == 0


# ── promotion decisions (pure) ───────────────────────────────────────────────────────────────────────────────────
def _rep(code, fid="zones_and_line_cross", days=15, cams=((300, 45, 5, 0),), usage=None, checkins=None):
    """cams: (online_hours, up, down, unrated) per camera."""
    rows = [{"camera": f"Camera {i}", "online_hours": oh, "alerts": u + d + n, "rated_correct": u, "rated_wrong": d,
             "unrated": n, "false_alerts_per_day": round(d / (oh / 24), 2) if (u + d) and oh else None}
            for i, (oh, u, d, n) in enumerate(cams, 1)]
    tot = {k: sum(r[k] for r in rows) for k in ("alerts", "rated_correct", "rated_wrong", "unrated")}
    r = {"schema": P.REPORT_SCHEMA, "shop_code": code, "pilot": {"window_days": days},
         "features": {fid: {**tot, "cameras": rows}}, "usage": usage or {"feature_days": {}},
         "checkins": checkins or []}
    r["checksum"] = P.checksum(r)
    return r


FEAT = {"id": "zones_and_line_cross", "name": "Zones", "status": "EXPERIMENTAL"}


def _one(reports, feat=FEAT, e2e=True):
    return P.decide_alert_feature(feat, reports, e2e)


def test_three_good_shops_promote_to_real_and_each_gate_holds_it_back():
    good = [_rep(f"P-{i}") for i in range(3)]  # 45/50 = 90%, 5 false over 12.5 days = 0.4/day
    d = _one(good)
    assert (d["decision"], d["proposed_status"], d["rated_alerts"], d["precision"]) == ("PROMOTE", "REAL", 150, 0.9)
    assert d["worst_camera_false_alerts_per_day"] == 0.4
    assert _one(good, e2e=False)["proposed_status"] == "BETA"
    assert _one(good[:2])["decision"] == "NOT_ENOUGH_DATA"
    assert _one(good[:2] + [_rep("P-x", days=13)])["decision"] == "NOT_ENOUGH_DATA"
    assert _one(good[:2] + [_rep("P-x", cams=((300, 40, 4, 6),))])["shops_counted"] == 2  # 88% rated
    small = [_rep(f"P-{i}", cams=((300, 15, 1, 0),)) for i in range(3)]  # 48 rated < 50
    assert _one(small)["decision"] == "NOT_ENOUGH_DATA"
    noisy = good[:2] + [_rep("P-n", cams=((24, 40, 6, 0), (300, 40, 2, 0)))]  # 6 false in 1 day
    d = _one(noisy)
    assert d["proposed_status"] == "BETA" and d["cameras_over_5_false_alerts"] == 1
    assert d["worst_camera"] == "P-n Camera 1"
    short = good[:2] + [_rep("P-s", cams=((20, 40, 9, 0), (300, 45, 1, 0)))]  # camera online 20 h is left out
    d = _one(short)
    assert d["proposed_status"] == "REAL" and any("under 24 h" in n for n in d["notes"])


def test_gate_boundaries_are_inclusive_exactly_as_the_plan_says():
    at = [_rep(f"P-{i}", cams=((240, 85, 15, 0),)) for i in range(3)]  # 85.0%, 15 false over 10 days = 1.5
    assert _one(at)["proposed_status"] == "REAL"
    below = [_rep("P-0", cams=((240, 84, 16, 0),))] + at[1:]  # 254/300 = 84.67%
    assert _one(below)["proposed_status"] == "BETA"
    five = [_rep(f"P-{i}", cams=((24, 95, 5, 0),)) for i in range(3)]  # exactly 5 false in 1 day
    assert _one(five)["proposed_status"] == "REAL"
    beta_edge = [_rep(f"P-{i}", cams=((240, 70, 30, 0),)) for i in range(3)]
    assert _one(beta_edge)["proposed_status"] == "BETA"
    under = [_rep("P-0", cams=((240, 69, 31, 0),))] + beta_edge[1:]
    assert _one(under)["proposed_status"] == "EXPERIMENTAL"


def test_below_the_gate_is_demoted_and_heuristics_never_rise():
    bad = [_rep(f"P-{i}", cams=((300, 30, 20, 0),)) for i in range(3)]  # 60%
    d = _one(bad, {**FEAT, "status": "BETA"})
    assert (d["decision"], d["proposed_status"]) == ("DEMOTE", "EXPERIMENTAL")
    d = _one([_rep(f"P-{i}") for i in range(3)], {**FEAT, "status": "REAL"}, e2e=False)
    assert (d["decision"], d["proposed_status"]) == ("DEMOTE", "BETA")
    fire = {"id": "fire_smoke_heuristic", "name": "Fire", "status": "EXPERIMENTAL"}
    d = _one([_rep(f"P-{i}", fid="fire_smoke_heuristic") for i in range(3)], fire)
    assert (d["decision"], d["proposed_status"]) == ("KEEP", "EXPERIMENTAL")
    assert any("heuristic" in r for r in d["reasons"])


def test_precision_is_pooled_and_a_weak_shop_is_flagged():
    reps = [_rep("P-a", cams=((300, 95, 5, 0),)), _rep("P-b", cams=((300, 95, 5, 0),)),
            _rep("P-c", cams=((300, 6, 6, 0),))]
    d = _one(reps)
    assert d["precision"] == round(196 / 212, 4) and d["proposed_status"] == "REAL"
    assert d["warnings"] == ["P-c: precision 50.0% on 12 rated alerts"]
    assert d["precision_95ci"] == list(wilson_interval(196, 212))


def test_wilson_interval_matches_published_values():
    # Newcombe (1998), Table I: 0/10 -> 0 to 0.2775; 10/10 -> 0.7225 to 1
    assert wilson_interval(0, 10) == (0.0, 0.2775)
    assert wilson_interval(10, 10) == (0.7225, 1.0)
    assert wilson_interval(9, 10) == (0.5958, 0.9821)
    assert wilson_interval(0, 0) is None


def test_features_without_alerts_are_left_to_the_owner_and_disabled_ones_skipped():
    reps = [_rep("P-1", usage={"feature_days": {"owner_reports": 9}}), _rep("P-2", usage={"feature_days": {}})]
    feats = [{"id": "owner_reports", "name": "Reports", "status": "EXPERIMENTAL"},
             {"id": "whatsapp_cloud_api", "name": "WA", "status": "DISABLED"}]
    out = P.decide(feats, reps, alert_features=set(), e2e_passed=lambda f: True)
    assert len(out) == 1 and out[0]["decision"] == "OWNER_DECIDES" and out[0]["shops_using"] == 1


# ── end to end: shops through the API, their downloads through the script ──────────────────────────────────────
SHOPS = [  # five shops with different sizes, accuracy and owner answers
    {"days": 15, "cameras": [{"name": "Door", "online_hours": 360, "alerts": {"intrusion": (40, 3, 1)}},
                             {"name": "Till", "online_hours": 300, "alerts": {"loitering": (12, 2, 0)}}],
     "checkins": [{"usefulness": 4, "would_pay": "yes", "monthly_price_inr": 500}]},
    {"days": 16, "cameras": [{"name": "Gate", "online_hours": 384, "alerts": {"intrusion": (30, 4, 0)}}],
     "checkins": [{"usefulness": 5, "would_pay": "yes", "monthly_price_inr": 800}]},
    {"days": 14.5, "cameras": [{"name": "Shop", "online_hours": 200, "alerts": {"after_hours": (25, 2, 2)}}],
     "checkins": [{"usefulness": 3, "would_pay": "maybe"}]},
    {"days": 10, "cameras": [{"name": "Back", "online_hours": 240, "alerts": {"intrusion": (2, 8, 0)}}],
     "checkins": [{"usefulness": 2, "would_pay": "no"}]},  # too short: listed, not counted
    {"days": 20, "cameras": [{"name": "Hall", "online_hours": 480, "alerts": {"intrusion": (10, 2, 10)}}]},  # 55% rated
]


def test_five_api_shops_through_the_promotion_script(app, client, tmp_path):
    files = []
    for i, spec in enumerate(SHOPS):
        _, h, _ = _build_shop(client, f"e2e{i}@example.com", spec, name=f"Shop {i}")
        rep = client.get("/api/pilot/report", headers=h).get_json()
        f = tmp_path / f"shop{i}.json"
        f.write_text(json.dumps(rep), encoding="utf-8")
        files.append(f)
    # a tampered copy and a repeated shop are refused
    bad = json.loads(files[0].read_text(encoding="utf-8"))
    bad["features"]["zones_and_line_cross"]["rated_wrong"] = 0
    (tmp_path / "tampered.json").write_text(json.dumps(bad), encoding="utf-8")
    (tmp_path / "zz_repeat.json").write_text(files[1].read_text(encoding="utf-8"), encoding="utf-8")

    out_md, out_json = tmp_path / "proposal.md", tmp_path / "proposal.json"
    assert pilot_promotion.main([str(tmp_path), "--out-md", str(out_md), "--out-json", str(out_json)]) == 0
    res = json.loads(out_json.read_text(encoding="utf-8"))
    assert len(res["reports"]) == 5 and len(res["refused"]) == 2
    z = next(d for d in res["decisions"] if d["feature_id"] == "zones_and_line_cross")
    # counted: shops 0, 1, 2 -> up 40+12+30+25 = 107, down 3+2+4+2 = 11
    assert (z["shops_counted"], z["shops_with_data"]) == (3, 5)
    assert (z["rated_correct"], z["rated_wrong"]) == (107, 11)
    assert z["precision"] == round(107 / 118, 4)
    assert z["precision_if_unrated_wrong"] == round((107 + 2 + 10) / (118 + 1 + 2 + 10 + 10 + 12), 4)
    assert z["worst_camera_false_alerts_per_day"] == round(4 / 16, 2)  # shop 1, 4 false over 16 days
    # zones_and_line_cross lists its Playwright specs (zone drawn, alerts rated) in features.yaml: REAL
    assert z["proposed_status"] == "REAL" and z["decision"] == "PROMOTE"
    fire = next(d for d in res["decisions"] if d["feature_id"] == "fire_smoke_heuristic")
    assert fire["decision"] == "NOT_ENOUGH_DATA"
    fb = res["feedback"]
    assert fb["checkins"] == 4 and fb["would_pay"] == {"yes": 2, "maybe": 1, "no": 1}
    assert fb["price_median_inr"] == 650 and fb["usefulness_mean"] == 3.5
    md = out_md.read_text(encoding="utf-8")
    assert "**PROMOTE**" in md and "checksum does not match" in md and "already given" in md
    assert "features.yaml is unchanged" in md


def test_script_fails_with_no_usable_report(tmp_path):
    (tmp_path / "x.json").write_text("{}", encoding="utf-8")
    assert pilot_promotion.main([str(tmp_path / "x.json"), "--out-md", str(tmp_path / "o.md")]) == 1


@pytest.mark.parametrize("path,feature", [
    ("/api/cameras", "camera_connection_wizard"), ("/api/auth/mfa/setup", "mfa_totp"), ("/api/auth/login",
     "multi_tenant_auth_rbac"), ("/api/assistant/rule-draft", "assistant_rule_drafting"),
    ("/api/assistant/chat", "owner_assistant"), ("/api/pilot/scorecard", "pilot_programme"), ("/api/nothing", None),
])
def test_paths_map_to_the_most_specific_feature(path, feature):
    from edge_core.feature_registry import feature_id_for_path
    assert feature_id_for_path(path) == feature


def test_the_organization_model_is_unchanged_by_pilots(app):
    # pilots live in their own tables; organizations gained no column
    assert "pilot" not in " ".join(c.name for c in Organization.__table__.c)


def test_no_false_alerts_per_day_until_a_camera_was_online_24_hours(app, client):
    # found by the browser test: 1 false alert on a camera online for seconds read as ~32,000 a day
    _, h, _ = _build_shop(client, "short@example.com", {"days": 14, "cameras": [
        {"name": "New", "online_hours": 23.5, "alerts": {"intrusion": (1, 1, 0)}},
        {"name": "Old", "online_hours": 24, "alerts": {"intrusion": (1, 1, 0)}}]})
    cams = {c["camera"]: c for c in client.get("/api/pilot/scorecard", headers=h).get_json()
            ["features"]["zones_and_line_cross"]["cameras"]}
    assert cams["New"]["false_alerts_per_day"] is None and cams["New"]["online_hours"] == 23.5
    assert cams["Old"]["false_alerts_per_day"] == 1.0


def test_checksum_survives_a_browser_saving_the_file(app, client):
    # found by the browser test: JavaScript writes 1.0 as 1, which broke the checksum of every downloaded report
    _, h, _ = _build_shop(client, "js@example.com", {"days": 14, "cameras": [
        {"name": "A", "online_hours": 336, "alerts": {"intrusion": (4, 0, 0)}}]})
    raw = client.get("/api/pilot/report", headers=h).get_data(as_text=True)
    assert ".0," in raw or ".0}" in raw  # the server's JSON does have whole-number floats
    js_like = json.loads(re.sub(r"(\d)\.0(?=[,}\]])", r"\1", raw))  # what JSON.stringify writes
    assert P.validate_report(js_like) == []
    js_like["features"]["zones_and_line_cross"]["rated_correct"] = 3
    assert P.validate_report(js_like) != []


def test_an_ended_pilot_keeps_its_window(app, client):
    _, h, org_id = _build_shop(client, "ended@example.com", {"days": 20, "cameras": [
        {"name": "A", "online_hours": 480, "alerts": {"intrusion": (3, 1, 0)}}]})
    assert client.post("/api/pilot/end", headers=h).status_code == 200
    enr = PilotEnrollment.query.filter_by(organization_id=org_id).one()
    enr.ended_at = enr.started_at + timedelta(days=14)
    cam = Camera.query.filter_by(organization_id=org_id).one()
    db.session.add(Event(organization_id=org_id, camera_id=cam.id, type="intrusion", severity="high",
                         occurred_at=enr.ended_at + timedelta(days=1), feedback="down"))  # after the pilot, in the past
    db.session.commit()
    card = client.get("/api/pilot/scorecard", headers=h).get_json()
    assert card["pilot"]["active"] is False and card["pilot"]["window_days"] == 14.0
    assert card["features"]["zones_and_line_cross"]["alerts"] == 4


def test_latest_answer_per_shop_is_the_newest():
    r = {"shop_code": "P-1", "checkins": [
        {"usefulness": 2, "would_pay": "no", "created_at": "2026-12-01T10:00:00Z"},
        {"usefulness": 5, "would_pay": "yes", "created_at": "2026-12-14T10:00:00Z"},
        {"usefulness": 3, "would_pay": "maybe", "created_at": "2026-12-07T10:00:00Z"}]}
    fb = P.feedback_summary([r])
    assert fb["latest_would_pay_by_shop"] == {"P-1": "yes"} and fb["would_pay"] == {"yes": 1, "maybe": 1, "no": 1}
