"""Phase 4 gate item: daily and weekly reports match the event log exactly.

For each report window the Events page's own API (/api/events, paged) is asked for the same window, and the
report's total, its fingerprint of event ids, its breakdowns and its CSV rows must all agree with it. Windows are
calendar days and ISO weeks in the shop's time zone, tested at local midnight and on daylight-saving days.
"""

import csv
import hashlib
import io
import random
from collections import Counter
from datetime import date, datetime, timedelta

import pytest

from backend.app import alerts
from backend.app.extensions import db
from backend.app.models import Camera, Event, Organization, Site
from backend.app.reports import period_bounds, period_report


def _shop(client, tz="Asia/Kolkata", email="r@example.com"):
    res = client.post("/api/auth/register", json={"organization_name": "Shop", "name": "O", "email": email,
                                                   "password": "password123"}).get_json()
    h = {"Authorization": f"Bearer {res['access_token']}"}
    org_id = res["organization"]["id"]
    assert client.put("/api/settings/alerts", headers=h, json={"timezone": tz}).status_code == 200
    site = Site.query.filter_by(organization_id=org_id).first()
    cams = []
    for name in ("Door", "Till"):
        cam = Camera(organization_id=org_id, site_id=site.id, name=name, rtsp_url_encrypted="x",
                     rtsp_url_masked="rtsp://***@h/")
        db.session.add(cam)
        cams.append(cam)
    db.session.commit()
    return h, org_id, cams


def _add(org_id, cam, at, kind="intrusion", severity="medium", feedback=None, **meta):
    evt = Event(organization_id=org_id, camera_id=cam.id, type=kind, severity=severity, occurred_at=at,
                feedback=feedback, meta_json=meta)
    db.session.add(evt)
    db.session.flush()
    return evt


def _event_log(client, h, start, end):
    """Every event the Events page lists for [start, end), following its pages."""
    out, cursor, total = [], None, None
    while True:
        url = f"/api/events?start={start}&end={end}&limit=7" + (f"&before={cursor}" if cursor else "")
        body = client.get(url, headers=h).get_json()
        total = body["total"] if total is None else total
        out += body["events"]
        cursor = body["next_cursor"]
        if not cursor:
            return out, total


def _check(client, h, rep):
    q = rep["events_page_query"]
    rows, total = _event_log(client, h, q["start"], q["end"])
    ids = sorted(e["id"] for e in rows)
    assert rep["total_events"] == total == len(ids)
    assert rep["event_ids_sha256"] == hashlib.sha256(",".join(map(str, ids)).encode()).hexdigest()
    assert {t["type"]: t["count"] for t in rep["by_type"]} == dict(Counter(e["type"] for e in rows))
    assert {c["camera_id"]: c["count"] for c in rep["by_camera"]} == dict(Counter(e["camera_id"] for e in rows))
    assert rep["by_severity"] == dict(Counter(e["severity"] for e in rows))
    return ids


def test_day_boundaries_follow_shop_midnight(client):
    h, org_id, (door, _) = _shop(client)
    day = date(2026, 12, 21)  # India: 00:00 local = 18:30 UTC the day before
    inside = [_add(org_id, door, datetime(2026, 12, 20, 18, 30)),        # 00:00:00 IST, first instant
              _add(org_id, door, datetime(2026, 12, 21, 18, 29, 59, 999000))]  # 23:59:59.999 IST
    outside = [_add(org_id, door, datetime(2026, 12, 20, 18, 29, 59)),   # 23:59:59 IST the day before
               _add(org_id, door, datetime(2026, 12, 21, 18, 30))]       # 00:00 IST the next day
    db.session.commit()
    rep = client.get(f"/api/reports/period?period=day&date={day}", headers=h).get_json()["report"]
    assert (rep["start"], rep["end"], rep["hours_in_period"]) == ("2026-12-20T18:30:00Z", "2026-12-21T18:30:00Z", 24.0)
    assert _check(client, h, rep) == sorted(e.id for e in inside)
    assert not {e.id for e in outside} & set(_check(client, h, rep))
    assert rep["detections_by_local_hour"][0] == 1 and rep["detections_by_local_hour"][23] == 1


@pytest.mark.parametrize("day, hours", [(date(2026, 3, 29), 23.0), (date(2026, 10, 25), 25.0), (date(2026, 7, 1), 24.0)])
def test_daylight_saving_days_are_23_or_25_hours(client, day, hours):
    h, org_id, (door, _) = _shop(client, tz="Europe/London")
    rep = period_report(org_id, "day", day)
    assert rep["hours_in_period"] == hours
    start = datetime.fromisoformat(rep["start"][:-1])
    end = datetime.fromisoformat(rep["end"][:-1])
    for at in (start, end - timedelta(microseconds=1000), start - timedelta(seconds=1), end):
        _add(org_id, door, at)
    db.session.commit()
    rep = period_report(org_id, "day", day)
    assert rep["total_events"] == 2
    _check(client, h, rep)


def test_random_month_every_day_and_week_matches_the_event_log(client):
    """300 events at random times over 5 weeks, all kinds, both cameras: every day and week must reconcile."""
    h, org_id, cams = _shop(client)
    rng = random.Random(20261224)
    kinds = ["intrusion", "loitering", "queue_surge", "camera_health", "test_alert", "service_observation",
             "after_hours", "ops_watch_alert"]
    first = datetime(2026, 11, 29, 18, 30)  # Monday 30 Nov 00:00 IST
    for _ in range(300):
        at = first + timedelta(seconds=rng.randrange(35 * 86400))
        _add(org_id, rng.choice(cams), at, kind=rng.choice(kinds), severity=rng.choice(["low", "medium", "high"]),
             feedback=rng.choice([None, None, "up", "down"]))
    # and a few exactly on local midnights
    for k in range(5):
        _add(org_id, cams[0], first + timedelta(days=k))
    db.session.commit()
    day_totals = {}
    for k in range(35):
        day = date(2026, 11, 30) + timedelta(days=k)
        rep = period_report(org_id, "day", day)
        _check(client, h, rep)
        day_totals[day] = rep["total_events"]
    assert sum(day_totals.values()) == Event.query.filter_by(organization_id=org_id).count() == 305
    for w in range(5):
        monday = date(2026, 11, 30) + timedelta(weeks=w)
        rep = period_report(org_id, "week", monday + timedelta(days=3))  # any day of the week gives that week
        assert rep["first_day"] == monday.isoformat()
        _check(client, h, rep)
        assert rep["total_events"] == sum(day_totals[monday + timedelta(days=i)] for i in range(7))


def test_kinds_feedback_and_csv_rows(client):
    h, org_id, (door, till) = _shop(client)
    at = datetime(2026, 12, 21, 6, 0)  # 11:30 IST
    _add(org_id, door, at, feedback="up")
    _add(org_id, door, at, feedback="down")
    _add(org_id, till, at, kind="loitering")
    _add(org_id, door, at, kind="camera_health")
    _add(org_id, door, at, kind="test_alert", severity="low")
    _add(org_id, till, at, kind="service_observation", severity="low")
    db.session.commit()
    rep = client.get("/api/reports/period?period=day&date=2026-12-21", headers=h).get_json()["report"]
    assert rep["by_kind"] == {"detection": 3, "camera_notice": 1, "test": 1, "observation": 1}
    assert rep["feedback"] == {"useful": 1, "false_alarm": 1, "unrated": 1}
    csv_res = client.get("/api/reports/period?period=day&date=2026-12-21&format=csv", headers=h)
    assert csv_res.mimetype == "text/csv"
    rows = list(csv.DictReader(io.StringIO(csv_res.get_data(as_text=True))))
    assert len(rows) == rep["total_events"] == 6
    assert {r["local_time (Asia/Kolkata)"] for r in rows} == {"2026-12-21 11:30:00"}
    assert sorted(r["rating"] for r in rows) == ["", "", "", "", "false alarm", "useful"]


def test_report_counts_alert_messages_for_its_events(client, app):
    from backend.app import channels
    from backend.app.models import AlertChannel
    from edge_core.crypto import encrypt_secret

    h, org_id, (door, _) = _shop(client)
    db.session.add(AlertChannel(organization_id=org_id, type="telegram", min_severity="low", config_json={
        "chat_id": "1", "bot_token_encrypted": encrypt_secret("1:x", app.config["FERNET_KEY"])}))
    db.session.commit()
    now = alerts.utcnow()
    for sev in ("medium", "high", "low"):
        alerts.evaluate_event(_add(org_id, door, now, severity=sev))
    db.session.commit()
    alerts.dispatch_pending(sender=lambda r, m: channels.SendResult(True, ref="1"))
    org = db.session.get(Organization, org_id)
    today = alerts.to_local(now, alerts.org_zone(org)).date()
    rep = period_report(org_id, "day", today)
    assert rep["alerts"]["messages_sent"] == 2 and rep["alerts"]["events_alerted"] == 2  # low is below the rule
    assert rep["alerts"]["sent_by_rule"] == {alerts.DEFAULT_RULE_NAME: 2}
    assert rep["alerts"]["by_channel"]["telegram"]["latency_s"]["n"] == 2
    assert rep["complete"] is False


def test_scheduled_daily_and_weekly_reports_send_once(client, app, monkeypatch):
    from backend.app import scheduler
    from backend.app.models import AlertChannel, AlertDelivery
    from edge_core.crypto import encrypt_secret

    h, org_id, (door, _) = _shop(client)
    client.put("/api/settings/alerts", headers=h, json={"report_hour": 8})
    db.session.add(AlertChannel(organization_id=org_id, type="telegram", min_severity="low", config_json={
        "chat_id": "1", "bot_token_encrypted": encrypt_secret("1:x", app.config["FERNET_KEY"])}))
    _add(org_id, door, datetime(2026, 12, 20, 6, 0))  # Sunday 11:30 IST
    db.session.commit()
    clock = {"now": datetime(2026, 12, 21, 2, 0)}  # Monday 07:30 IST: before the report hour
    monkeypatch.setattr(scheduler, "utcnow", lambda: clock["now"])
    assert scheduler.send_scheduled_reports(app) == 0
    clock["now"] = datetime(2026, 12, 21, 2, 45)  # 08:15 IST
    assert scheduler.send_scheduled_reports(app) == 2  # Sunday's daily report and last week's report
    assert scheduler.send_scheduled_reports(app) == 0  # not again
    texts = [r.text for r in AlertDelivery.query.filter_by(organization_id=org_id, kind="report").order_by(AlertDelivery.id)]
    assert texts[0].startswith("Daily report, 2026-12-20 (Asia/Kolkata)\nEvents: 1 (detections 1")
    assert texts[1].startswith("Weekly report, 2026-12-14 to 2026-12-20 (Asia/Kolkata)\nEvents: 1")


def test_week_starts_monday_in_shop_time(client):
    _, org_id, _ = _shop(client)
    org = db.session.get(Organization, org_id)
    first, start, end = period_bounds(org, "week", date(2026, 12, 27))  # a Sunday
    assert first == date(2026, 12, 21) and (end - start) == timedelta(days=7)
    assert start == datetime(2026, 12, 20, 18, 30)
