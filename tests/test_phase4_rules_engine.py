"""Phase 4: the alert rules engine (matching, schedule, count, cool-down, quiet hours, channels) and the sender.

These are unit and API tests with fake senders and fixed times. Real Telegram delivery is measured separately
(scripts/phase4/telegram_latency.py) because it needs the owner's own bot.
"""

from datetime import datetime, timedelta

import pytest

from backend.app import alerts, channels
from backend.app.extensions import db
from backend.app.models import AlertChannel, AlertDelivery, AlertRule, Camera, EdgeAgent, Event, Organization, Zone
from edge_core.crypto import encrypt_secret

UTC_EVENING = datetime(2026, 12, 21, 17, 30)  # Monday 23:00 in India (UTC+5:30), 17:30 UTC


def _register(client, email="own@example.com"):
    res = client.post("/api/auth/register", json={"organization_name": email, "name": "Owner", "email": email,
                                                   "password": "password123"})
    assert res.status_code == 201
    body = res.get_json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["organization"]["id"]


def _telegram(app, org_id, min_severity="low"):
    ch = AlertChannel(organization_id=org_id, type="telegram", enabled=True, min_severity=min_severity,
                      config_json={"chat_id": "42", "bot_token_encrypted": encrypt_secret(
                          "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZ", app.config["FERNET_KEY"])})
    db.session.add(ch)
    db.session.commit()
    return ch


def _camera(org_id, name="Door"):
    from backend.app.models import Site

    site = Site.query.filter_by(organization_id=org_id).first()
    cam = Camera(organization_id=org_id, site_id=site.id, name=name, rtsp_url_encrypted="x", rtsp_url_masked="rtsp://***@h/")
    db.session.add(cam)
    db.session.commit()
    return cam


def _event(org_id, cam, kind="intrusion", severity="medium", at=UTC_EVENING, **meta):
    evt = Event(organization_id=org_id, camera_id=cam.id, type=kind, severity=severity, occurred_at=at,
                meta_json=meta)
    db.session.add(evt)
    db.session.flush()
    return evt


def _rule(org_id, **kw):
    fields = {"name": "Rule", "event_types": ["*"], "camera_ids": [], "zone_ids": [], "min_severity": "low",
              "schedule_json": {}, "min_count": 1, "window_minutes": 10, "cooldown_seconds": 0, "channel_ids": []}
    fields.update(kw)
    rule = AlertRule(organization_id=org_id, **fields)
    db.session.add(rule)
    db.session.commit()
    return rule


def _only_rule(org_id, **kw):
    AlertRule.query.filter_by(organization_id=org_id).delete()
    return _rule(org_id, **kw)


def _statuses(rows):
    return [(r.rule_name, r.status, r.reason) for r in rows]


# -- defaults ---------------------------------------------------------------------------------------------------
def test_new_shop_gets_one_default_rule(client):
    h, _ = _register(client)
    rules = client.get("/api/alert-rules", headers=h).get_json()["rules"]
    assert [(r["name"], r["event_types"], r["min_severity"], r["is_default"]) for r in rules] == [
        (alerts.DEFAULT_RULE_NAME, ["*"], "medium", True)]


def test_default_rule_sends_medium_and_above_only(client, app):
    _, org_id = _register(client)
    _telegram(app, org_id)
    cam = _camera(org_id)
    assert _statuses(alerts.evaluate_event(_event(org_id, cam, severity="low"))) == []
    assert _statuses(alerts.evaluate_event(_event(org_id, cam, severity="medium"))) == [
        (alerts.DEFAULT_RULE_NAME, "pending", None)]


# -- matching ---------------------------------------------------------------------------------------------------
def test_rule_filters_type_camera_zone_and_measured_value(client, app):
    _, org_id = _register(client)
    _telegram(app, org_id)
    door, till = _camera(org_id, "Door"), _camera(org_id, "Till")
    zone = Zone(organization_id=org_id, camera_id=till.id, name="Queue", type="queue", polygon_json=[])
    db.session.add(zone)
    db.session.commit()
    _only_rule(org_id, name="Long queue at the till", event_types=["queue_surge"], camera_ids=[till.id],
               zone_ids=[zone.id], field="queue_length", field_min=5)
    ev = lambda cam, **m: alerts.evaluate_event(_event(org_id, cam, kind=m.pop("kind", "queue_surge"), **m))  # noqa: E731
    assert ev(door, zone_id=zone.id, queue_length=9) == []            # wrong camera
    assert ev(till, kind="intrusion", zone_id=zone.id) == []          # wrong type
    assert ev(till, zone_id=None, queue_length=9) == []               # wrong zone
    assert ev(till, zone_id=zone.id, queue_length=4) == []            # below the threshold
    assert ev(till, zone_id=zone.id) == []                            # value missing: never assumed
    assert len(ev(till, zone_id=zone.id, queue_length=5)) == 1        # at the threshold


def test_flow_observations_never_alert(client, app):
    _, org_id = _register(client)
    _telegram(app, org_id)
    cam = _camera(org_id)
    assert alerts.evaluate_event(_event(org_id, cam, kind="service_observation", severity="high")) == []


# -- schedule in the shop's own time zone -----------------------------------------------------------------------
@pytest.mark.parametrize("utc, expected", [
    (datetime(2026, 12, 21, 16, 29), False),  # Mon 21:59 IST, before the start
    (datetime(2026, 12, 21, 16, 30), True),   # Mon 22:00 IST
    (datetime(2026, 12, 21, 20, 30), True),   # Tue 02:00 IST: the night that began on Monday
    (datetime(2026, 12, 22, 0, 29), True),    # Tue 05:59 IST
    (datetime(2026, 12, 22, 0, 30), False),   # Tue 06:00 IST, the end is not included
    (datetime(2026, 12, 22, 17, 0), False),   # Tue 22:30 IST: Tuesday night is not in the schedule
])
def test_overnight_schedule_uses_shop_time(client, app, utc, expected):
    _, org_id = _register(client)
    _telegram(app, org_id)
    cam = _camera(org_id)
    _only_rule(org_id, name="Monday night", schedule_json={"days": [0], "start": "22:00", "end": "06:00"})
    assert bool(alerts.evaluate_event(_event(org_id, cam, at=utc), now=utc)) is expected


# -- count in a window and cool-down ----------------------------------------------------------------------------
def test_needs_n_events_in_window(client, app):
    _, org_id = _register(client)
    _telegram(app, org_id)
    cam = _camera(org_id)
    _only_rule(org_id, name="3 in 10 min", min_count=3, window_minutes=10)
    t0 = UTC_EVENING
    results = [len(alerts.evaluate_event(_event(org_id, cam, at=t0 + timedelta(minutes=m)), now=t0))
               for m in (0, 4, 8, 25)]
    assert results == [0, 0, 1, 0]  # the third within 10 minutes alerts; one 17 minutes later does not


def test_cooldown_is_per_camera_and_type(client, app):
    _, org_id = _register(client)
    _telegram(app, org_id)
    door, back = _camera(org_id, "Door"), _camera(org_id, "Back")
    _only_rule(org_id, name="Doors", cooldown_seconds=300)
    t0 = UTC_EVENING
    first = alerts.evaluate_event(_event(org_id, door, at=t0), now=t0)
    again = alerts.evaluate_event(_event(org_id, door, at=t0), now=t0 + timedelta(seconds=60))
    other_cam = alerts.evaluate_event(_event(org_id, back, at=t0), now=t0 + timedelta(seconds=60))
    other_type = alerts.evaluate_event(_event(org_id, door, kind="loitering", at=t0), now=t0 + timedelta(seconds=60))
    later = alerts.evaluate_event(_event(org_id, door, at=t0), now=t0 + timedelta(seconds=301))
    assert [r.status for r in first] == ["pending"]
    assert _statuses(again) == [("Doors", "suppressed", "cooldown")]
    assert [r.status for r in other_cam + other_type + later] == ["pending", "pending", "pending"]


# -- quiet hours (the old code compared UTC hours; India is 5.5 h ahead) ----------------------------------------
def test_quiet_hours_use_shop_time_and_let_high_through(client, app):
    _, org_id = _register(client)
    _telegram(app, org_id)
    cam = _camera(org_id)
    org = db.session.get(Organization, org_id)
    org.quiet_hours_start, org.quiet_hours_end = 22, 6
    db.session.commit()
    _only_rule(org_id, name="All")
    now = UTC_EVENING  # 17:30 UTC is outside 22-06 in UTC, but 23:00 in India is inside
    assert _statuses(alerts.evaluate_event(_event(org_id, cam), now=now)) == [("All", "suppressed", "quiet_hours")]
    assert [r.status for r in alerts.evaluate_event(_event(org_id, cam, severity="high"), now=now)] == ["pending"]
    org.quiet_hours_allow_high = False
    db.session.commit()
    assert [r.reason for r in alerts.evaluate_event(_event(org_id, cam, severity="high"), now=now)] == ["quiet_hours"]
    _only_rule(org_id, name="Night guard", send_in_quiet_hours=True)
    assert [r.status for r in alerts.evaluate_event(_event(org_id, cam), now=now)] == ["pending"]
    noon = datetime(2026, 12, 22, 6, 30)  # 12:00 IST
    assert [r.status for r in alerts.evaluate_event(_event(org_id, cam, at=noon), now=noon)] == ["pending"]


# -- channels ---------------------------------------------------------------------------------------------------
def test_one_message_per_channel_even_when_two_rules_match(client, app):
    _, org_id = _register(client)
    _telegram(app, org_id)
    cam = _camera(org_id)
    _rule(org_id, name="Back door at night")  # the default rule also matches
    rows = alerts.evaluate_event(_event(org_id, cam))
    assert _statuses(rows) == [("Back door at night", "pending", None),
                               (alerts.DEFAULT_RULE_NAME, "suppressed", "already_sent_by_rule")]


def test_channel_minimum_and_missing_channel_are_recorded(client, app):
    _, org_id = _register(client)
    cam = _camera(org_id)
    assert [r.reason for r in alerts.evaluate_event(_event(org_id, cam))] == ["no_channel"]
    _telegram(app, org_id, min_severity="high")
    assert [r.reason for r in alerts.evaluate_event(_event(org_id, cam))] == ["below_channel_minimum"]


def test_rule_can_target_one_channel(client, app):
    _, org_id = _register(client)
    tg = _telegram(app, org_id)
    app.config.update(SMTP_HOST="smtp.test", SMTP_FROM="alerts@test")
    em = AlertChannel(organization_id=org_id, type="email", enabled=True, min_severity="low",
                      config_json={"to": ["owner@test"]})
    db.session.add(em)
    db.session.commit()
    cam = _camera(org_id)
    _only_rule(org_id, name="Email only", channel_ids=[em.id])
    rows = alerts.evaluate_event(_event(org_id, cam))
    assert [(r.channel_type, r.status) for r in rows] == [("email", "pending")]
    _only_rule(org_id, name="All")
    assert sorted(r.channel_type for r in alerts.evaluate_event(_event(org_id, cam))) == ["email", "telegram"]
    assert tg.id


# -- sender: retries, back-off, failures ------------------------------------------------------------------------
def _queue_one(client, app):
    _, org_id = _register(client)
    _telegram(app, org_id)
    cam = _camera(org_id)
    t0 = alerts.utcnow() - timedelta(seconds=3)
    (row,) = alerts.evaluate_event(_event(org_id, cam, at=t0))
    db.session.commit()
    return row, t0


def test_retryable_failure_backs_off_then_sends(client, app):
    row, t0 = _queue_one(client, app)
    answers = [channels.SendResult(False, error="Telegram unreachable (URLError)", retryable=True),
               channels.SendResult(True, ref="99")]
    send = lambda r, m: answers.pop(0)  # noqa: E731
    alerts.dispatch_pending(sender=send)
    db.session.refresh(row)
    assert (row.status, row.attempts, row.error) == ("pending", 1, "Telegram unreachable (URLError)")
    wait = (row.next_attempt_at - alerts.utcnow()).total_seconds()
    assert 3.5 < wait <= 5.0
    assert alerts.dispatch_pending(sender=send) == 0  # not due yet
    alerts.dispatch_pending(now=alerts.utcnow() + timedelta(seconds=6), sender=send)
    db.session.refresh(row)
    assert (row.status, row.attempts, row.provider_ref) == ("sent", 2, "99")
    assert row.latency_s >= 3.0 and row.send_ms is not None


def test_telegram_retry_after_is_honoured_and_attempts_are_capped(client, app):
    row, _ = _queue_one(client, app)
    busy = lambda r, m: channels.SendResult(False, error="Telegram 429", retryable=True, retry_after=37)  # noqa: E731
    alerts.dispatch_pending(sender=busy)
    db.session.refresh(row)
    assert 35 < (row.next_attempt_at - alerts.utcnow()).total_seconds() <= 37
    for _ in range(alerts.MAX_ATTEMPTS):
        alerts.dispatch_pending(now=alerts.utcnow() + timedelta(days=1), sender=busy)
    db.session.refresh(row)
    assert (row.status, row.attempts) == ("failed", alerts.MAX_ATTEMPTS)


def test_refused_message_is_not_retried(client, app):
    row, _ = _queue_one(client, app)
    alerts.dispatch_pending(sender=lambda r, m: channels.SendResult(False, error="Telegram 400: chat not found"))
    db.session.refresh(row)
    assert (row.status, row.attempts, row.error) == ("failed", 1, "Telegram 400: chat not found")


def test_send_cut_off_by_restart_is_tried_again(client, app):
    row, _ = _queue_one(client, app)
    row.status, row.next_attempt_at = "sending", alerts.utcnow() - timedelta(minutes=alerts.STUCK_SENDING_MIN + 1)
    db.session.commit()
    alerts.dispatch_pending(sender=lambda r, m: channels.SendResult(True, ref="1"))
    db.session.refresh(row)
    assert row.status == "sent"


def test_alert_text_names_rule_camera_zone_and_local_time(client, app):
    app.config["PUBLIC_APP_URL"] = "https://app.example"
    _, org_id = _register(client)
    _telegram(app, org_id)
    cam = _camera(org_id, "Back door")
    zone = Zone(organization_id=org_id, camera_id=cam.id, name="Stock room", type="restricted", polygon_json=[])
    db.session.add(zone)
    db.session.commit()
    _only_rule(org_id, name="After-hours back door")
    evt = _event(org_id, cam, severity="high", at=datetime(2026, 12, 21, 17, 30, 5), zone_id=zone.id)
    (row,) = alerts.evaluate_event(evt)
    db.session.commit()
    msg = alerts.build_message(row)
    assert msg.title == "[HIGH] Someone in a watched area"
    assert "Camera: Back door · zone: Stock room" in msg.body
    assert "When: 21 Dec 2026, 23:00:05 (Asia/Kolkata)" in msg.body
    assert "Rule: After-hours back door" in msg.body
    assert "late" in msg.body  # the event was long ago when this test runs
    assert msg.url == f"https://app.example/events?event={evt.id}"


# -- wiring: upload, heartbeat, owner watch rules, offline notice ----------------------------------------------
def _paired(client, email="wire@example.com"):
    from backend.app import edge_routes

    edge_routes._PAIR_ATTEMPTS.clear()
    h, org_id = _register(client, email)
    site = client.post("/api/sites", headers=h, json={"name": "Shop"}).get_json()
    code = client.post(f"/api/sites/{site['id']}/pairing-code", headers=h, json={}).get_json()["code"]
    paired = client.post("/api/edge/pair", json={"code": code, "agent_name": "Shop PC"}).get_json()
    agent = db.session.get(EdgeAgent, paired["agent_id"])
    cam = Camera(organization_id=org_id, site_id=site["id"], edge_agent_id=agent.id, name="Door",
                 rtsp_url_encrypted="x", rtsp_url_masked="rtsp://***@h/")
    db.session.add(cam)
    db.session.commit()
    return h, org_id, agent, cam, {"X-API-Key": paired["api_key"]}


def test_upload_queues_alert_and_event_shows_it(client, app):
    h, org_id, _, cam, ak = _paired(client)
    _telegram(app, org_id)
    res = client.post("/api/edge/events", headers=ak, json={"camera_id": cam.id, "type": "intrusion",
                                                            "severity": "high"})
    assert res.status_code == 201
    eid = res.get_json()["event"]["id"]
    rows = client.get(f"/api/events/{eid}/deliveries", headers=h).get_json()["deliveries"]
    assert [(d["rule_name"], d["channel_type"], d["status"]) for d in rows] == [
        (alerts.DEFAULT_RULE_NAME, "telegram", "pending")]
    other_h, _ = _register(client, "other@example.com")
    assert client.get(f"/api/events/{eid}/deliveries", headers=other_h).status_code == 404


def test_camera_health_goes_through_the_rules_once(client, app):
    _, org_id, _, cam, ak = _paired(client)
    _telegram(app, org_id)
    res = client.post("/api/edge/heartbeat", headers=ak, json={"cameras": [
        {"camera_id": cam.id, "status": "online", "health_state": "blocked"}]})
    assert res.status_code == 200
    evt = Event.query.filter_by(camera_id=cam.id, type="camera_health").one()
    assert [(d.kind, d.status) for d in AlertDelivery.query.filter_by(event_id=evt.id)] == [("alert", "pending")]
    assert AlertDelivery.query.filter_by(organization_id=org_id, kind="notice").count() == 0


def test_offline_notice_uses_shop_time(client, app):
    from backend.app.scheduler import alert_offline_sites

    _, org_id, agent, _, _ = _paired(client)
    _telegram(app, org_id)
    agent.last_heartbeat_at = datetime(2026, 12, 21, 17, 30)
    db.session.commit()
    assert alert_offline_sites(app) == 1
    (row,) = AlertDelivery.query.filter_by(organization_id=org_id, kind="notice").all()
    assert row.status == "pending" and "offline since 23:00" in row.text


def test_owner_watch_alerts_are_alerted_but_the_observation_is_not(client, app):
    import uuid

    from backend.app.models import OperationalRule

    _, org_id, _, cam, ak = _paired(client)
    _telegram(app, org_id)
    zone = Zone(organization_id=org_id, camera_id=cam.id, name="Queue", type="queue", polygon_json=[])
    db.session.add(zone)
    db.session.add(OperationalRule(organization_id=org_id, camera_id=cam.id, requirement="Tell me if 3 wait",
                                   metric="queue_depth", threshold=3, cooldown_seconds=120))
    db.session.commit()
    res = client.post("/api/edge/events", headers=ak, json={
        "camera_id": cam.id, "type": "service_observation", "source_uid": str(uuid.uuid4()),
        "occurred_at": alerts.utcnow().isoformat() + "Z",
        "meta_json": {"source": "edge_onnx", "schema": "service_flow_v1", "zone_id": zone.id, "queue_depth": 5,
                      "longest_wait_seconds": 40}})
    assert res.status_code == 201 and res.get_json()["alerts_created"] == 1
    watch = Event.query.filter_by(camera_id=cam.id, type="ops_watch_alert").one()
    assert [d.status for d in AlertDelivery.query.filter_by(event_id=watch.id)] == ["pending"]
    assert AlertDelivery.query.filter_by(event_id=res.get_json()["event"]["id"]).count() == 0


# -- API: validation and roles ----------------------------------------------------------------------------------
def test_rule_api_validates_and_keeps_shops_apart(client, app):
    h, org_id = _register(client)
    other_h, other_org = _register(client, "b@example.com")
    other_cam = _camera(other_org)
    good = {"name": "Night door", "event_types": ["intrusion"], "min_severity": "high",
            "schedule": {"days": [0, 1, 2, 3, 4], "start": "22:00", "end": "06:00"}, "cooldown_seconds": 120}
    res = client.post("/api/alert-rules", headers=h, json=good)
    assert res.status_code == 201
    rule = res.get_json()["rule"]
    assert rule["schedule"] == {"days": [0, 1, 2, 3, 4], "start": "22:00", "end": "06:00"}
    for bad in ({**good, "name": ""}, {**good, "event_types": []}, {**good, "min_severity": "urgent"},
                {**good, "schedule": {"start": "25:00", "end": "06:00"}}, {**good, "camera_ids": [other_cam.id]},
                {**good, "field": "queue_length", "field_min": 3}, {**good, "cooldown_seconds": -1}):
        assert client.post("/api/alert-rules", headers=h, json=bad).status_code == 400, bad
    assert client.put(f"/api/alert-rules/{rule['id']}", headers=other_h, json={"enabled": False}).status_code == 404
    upd = client.put(f"/api/alert-rules/{rule['id']}", headers=h, json={"enabled": False})
    assert upd.status_code == 200 and upd.get_json()["rule"]["enabled"] is False
    assert client.delete(f"/api/alert-rules/{rule['id']}", headers=h).get_json()["deleted"] is True  # + change_id (Phase 7 undo)


def test_only_owner_and_manager_change_alerts(client, app):
    h, _ = _register(client)
    for role in ("manager", "installer"):
        assert client.post("/api/users/invite", headers=h, json={"name": role, "email": f"{role}@x.com",
                                                                 "password": "password123", "role": role}).status_code == 201
    tok = lambda e: {"Authorization": "Bearer " + client.post("/api/auth/login", json={  # noqa: E731
        "email": e, "password": "password123"}).get_json()["access_token"]}
    mgr, inst = tok("manager@x.com"), tok("installer@x.com")
    rule = {"name": "R", "event_types": ["*"]}
    assert client.post("/api/alert-rules", headers=mgr, json=rule).status_code == 201
    assert client.post("/api/alert-rules", headers=inst, json=rule).status_code == 403
    assert client.put("/api/settings/alerts", headers=inst, json={"quiet_hours_start": 1}).status_code == 403
    assert client.put("/api/alert-channels/email", headers=inst, json={"to": ["a@b.co"]}).status_code == 403
    assert client.get("/api/alert-rules", headers=inst).status_code == 200


def test_settings_validate_time_zone_hours_and_token(client):
    h, _ = _register(client)
    ok = client.put("/api/settings/alerts", headers=h, json={"timezone": "Europe/London", "quiet_hours_start": 23,
                                                             "quiet_hours_end": 7, "report_hour": 8,
                                                             "quiet_hours_allow_high": False})
    assert ok.status_code == 200
    org = ok.get_json()["organization"]
    assert (org["timezone"], org["report_hour"], org["quiet_hours_allow_high"]) == ("Europe/London", 8, False)
    for bad in ({"timezone": "Mars/Base"}, {"quiet_hours_start": 24}, {"report_hour": "8"},
                {"bot_token": "not-a-token"}, {"min_severity": "urgent"}):
        assert client.put("/api/settings/alerts", headers=h, json=bad).status_code == 400, bad


def test_rule_stats_count_ratings_and_false_alarms(client, app):
    h, org_id = _register(client)
    _telegram(app, org_id)
    cam = _camera(org_id)
    _only_rule(org_id, name="Door")
    now = alerts.utcnow()
    evts = [_event(org_id, cam, at=now - timedelta(minutes=i)) for i in range(4)]
    for e in evts:
        alerts.evaluate_event(e, now=now)
    db.session.commit()
    alerts.dispatch_pending(sender=lambda r, m: channels.SendResult(True, ref="1"))
    evts[0].feedback, evts[1].feedback, evts[2].feedback = "up", "down", "down"
    db.session.commit()
    stats = client.get("/api/alert-rules/stats?days=7", headers=h).get_json()["rules"]
    door = next(s for s in stats if s["rule_name"] == "Door")
    assert (door["messages_sent"], door["useful"], door["false_alarm"], door["unrated"]) == (4, 1, 2, 1)
    assert door["false_alarms_per_camera_per_day"] == round(2 / 1 / 7, 3)
    assert door["useful_share"] == round(1 / 3, 3)
    assert door["latency_s"]["telegram"]["n"] == 4


def test_catalogue_lists_every_metric_with_its_status(client):
    h, _ = _register(client)
    metrics = client.get("/api/metrics/catalogue", headers=h).get_json()["metrics"]
    ids = {m["id"] for m in metrics}
    assert {"intrusion", "queue_surge", "camera_health", "fire_smoke_experimental"} <= ids
    for m in metrics:
        assert m["definition"] and m["unit"] and m["source"] and m["accuracy_status"]
    assert next(m for m in metrics if m["id"] == "test_alert")["accuracy_status"] == "NOT A DETECTION"
