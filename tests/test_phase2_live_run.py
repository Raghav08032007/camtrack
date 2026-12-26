"""Phase 2: latency stamps on events, camera status history, and the live-run accuracy report.

The live-run numbers below are worked out by hand in the comments; the endpoint must match them exactly.
"""

from datetime import timedelta
from types import SimpleNamespace

from backend.app import edge_routes, is_flask_db_command
from backend.app.accuracy_routes import coverage_hours
from backend.app.extensions import db
from backend.app.models import AlertChannel, Camera, CameraStatusChange, EdgeAgent, Event
from backend.app.scheduler import alert_offline_sites, mark_stale_cameras_offline, utcnow
from edge_core.crypto import encrypt_secret


def _register(client, email):
    res = client.post("/api/auth/register", json={"organization_name": email, "name": "Owner", "email": email,
                                                   "password": "password123"})
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def _paired_camera(client, email, name="Door"):
    """A signed-up owner, a paired agent and one camera on it (offline until the agent reports)."""
    edge_routes._PAIR_ATTEMPTS.clear()
    h = _register(client, email)
    site = client.post("/api/sites", headers=h, json={"name": "Shop"}).get_json()
    code = client.post(f"/api/sites/{site['id']}/pairing-code", headers=h, json={}).get_json()["code"]
    paired = client.post("/api/edge/pair", json={"code": code, "agent_name": "Shop PC"}).get_json()
    agent = db.session.get(EdgeAgent, paired["agent_id"])
    cam = Camera(organization_id=agent.organization_id, site_id=site["id"], edge_agent_id=agent.id, name=name,
                 rtsp_url_encrypted="x", rtsp_url_masked="rtsp://***@192.168.1.64:554/")
    db.session.add(cam)
    db.session.commit()
    return h, cam, agent, {"X-API-Key": paired["api_key"]}


def _iso(dt):
    return dt.isoformat() + "Z"


# ---------- latency stamps ----------

def test_event_keeps_agent_processing_time_and_gets_upload_delay(client, app):
    _, cam, _, ak = _paired_camera(client, "lat1@example.com")
    occurred = utcnow() - timedelta(seconds=3)
    res = client.post("/api/edge/events", headers=ak, json={
        "camera_id": cam.id, "type": "intrusion", "severity": "high", "occurred_at": _iso(occurred),
        "meta_json": {"zone": "Back door", "latency": {"process_ms": 42.5}}})
    assert res.status_code == 201
    lat = res.get_json()["event"]["meta_json"]["latency"]
    assert lat["process_ms"] == 42.5                      # measured on the agent, kept as sent
    assert 3.0 <= lat["upload_delay_s"] < 30.0            # server receive time minus the observation time
    assert lat["received_at"].endswith("Z")
    assert "notified_at" not in lat                       # no alert channel, so nothing was sent
    assert res.get_json()["event"]["meta_json"]["zone"] == "Back door"


def test_notified_at_is_stamped_only_when_telegram_accepts_the_alert(client, app, monkeypatch):
    """Phase 4: the upload only queues the alert; the background sender stamps the event when Telegram accepts."""
    import io
    import json as _json

    from backend.app import alerts, channels

    _, cam, agent, ak = _paired_camera(client, "lat2@example.com")
    db.session.add(AlertChannel(organization_id=agent.organization_id, type="telegram", enabled=True,
                                min_severity="medium", config_json={
                                    "chat_id": "1", "bot_token_encrypted": encrypt_secret("123:ABC", app.config["FERNET_KEY"])}))
    db.session.commit()
    calls = []

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def accept(req, timeout):
        calls.append(req.full_url)
        return _Resp(_json.dumps({"ok": True, "result": {"message_id": 7}}).encode())
    monkeypatch.setattr(channels.urlrequest, "urlopen", accept)
    ok = client.post("/api/edge/events", headers=ak, json={"camera_id": cam.id, "type": "intrusion", "severity": "high",
                                                            "occurred_at": _iso(utcnow() - timedelta(seconds=2))})
    assert ok.status_code == 201 and calls == []          # nothing is sent inside the upload
    alerts.dispatch_pending()
    assert len(calls) == 1 and calls[0].endswith("/sendMessage")
    evt = db.session.get(Event, ok.get_json()["event"]["id"])
    lat = evt.meta_json["latency"]
    assert lat["channels_sent"] == 1 and lat["notified_at"].endswith("Z")
    assert lat["notify_delay_s"] >= lat["upload_delay_s"] >= 2.0

    def refuse(req, timeout):
        raise OSError("network down")
    monkeypatch.setattr(channels.urlrequest, "urlopen", refuse)
    failed = client.post("/api/edge/events", headers=ak, json={"camera_id": cam.id, "type": "intrusion", "severity": "high"})
    assert failed.status_code == 201
    alerts.dispatch_pending()
    lat = db.session.get(Event, failed.get_json()["event"]["id"]).meta_json["latency"]
    assert "notified_at" not in lat and "channels_sent" not in lat   # a failed send is not a notification


def test_event_meta_must_be_a_json_object(client, app):
    _, cam, _, ak = _paired_camera(client, "lat3@example.com")
    res = client.post("/api/edge/events", headers=ak, json={"camera_id": cam.id, "type": "intrusion", "meta_json": ["x"]})
    assert res.status_code == 400


# ---------- camera status history ----------

def _changes(cam_id):
    return [(c.previous, c.status, c.source) for c in
            CameraStatusChange.query.filter_by(camera_id=cam_id).order_by(CameraStatusChange.id).all()]


def test_every_camera_status_change_is_recorded_once(client, app):
    _, cam, agent, ak = _paired_camera(client, "st1@example.com")
    beat = lambda status: client.post("/api/edge/heartbeat", headers=ak, json={"cameras": [{"camera_id": cam.id, "status": status}]})
    assert beat("online").status_code == 200
    assert beat("online").status_code == 200              # same status again: no new row
    beat("degraded")
    beat("online")
    assert _changes(cam.id) == [("offline", "online", "heartbeat"), ("online", "degraded", "heartbeat"),
                                ("degraded", "online", "heartbeat")]

    # Camera stops being seen: recorded as offline from when it was last seen, not from when the check ran
    seen = utcnow() - timedelta(minutes=10)
    db.session.get(Camera, cam.id).last_seen_at = seen
    db.session.commit()
    assert mark_stale_cameras_offline(app) == 1
    last = CameraStatusChange.query.filter_by(camera_id=cam.id).order_by(CameraStatusChange.id.desc()).first()
    assert (last.previous, last.status, last.source, last.changed_at) == ("online", "offline", "stale_check", seen)


def test_silent_agent_marks_its_cameras_offline_from_its_last_heartbeat(client, app):
    _, cam, agent, ak = _paired_camera(client, "st2@example.com")
    client.post("/api/edge/heartbeat", headers=ak, json={"cameras": [{"camera_id": cam.id, "status": "online"}]})
    silent_since = utcnow() - timedelta(minutes=5)
    a = db.session.get(EdgeAgent, agent.id)
    a.last_heartbeat_at = silent_since
    db.session.commit()
    assert alert_offline_sites(app) == 1
    last = CameraStatusChange.query.filter_by(camera_id=cam.id).order_by(CameraStatusChange.id.desc()).first()
    assert (last.status, last.source, last.changed_at) == ("offline", "agent_silent", silent_since)


# ---------- coverage arithmetic ----------

def _row(at, status, previous):
    return SimpleNamespace(changed_at=at, status=status, previous=previous)


def test_coverage_counts_only_online_hours():
    t0 = utcnow().replace(microsecond=0) - timedelta(days=5)
    h = lambda n: t0 + timedelta(hours=n)
    # online from before the window, offline 10 h -> 16 h, then online to the end of a 48 h window
    rows = [_row(h(-1), "online", "offline"), _row(h(10), "offline", "online"), _row(h(16), "online", "offline")]
    assert coverage_hours(rows, "online", h(-30), h(0), h(48)) == {"online": 42.0, "not_online": 6.0, "unknown": 0.0}
    # degraded counts as not covered
    rows = [_row(h(-1), "online", "offline"), _row(h(12), "degraded", "online")]
    assert coverage_hours(rows, "degraded", h(-30), h(0), h(24)) == {"online": 12.0, "not_online": 12.0, "unknown": 0.0}
    # camera added 6 h into the window: hours before it existed do not count at all
    rows = [_row(h(7), "online", "offline")]
    assert coverage_hours(rows, "online", h(6), h(0), h(24)) == {"online": 17.0, "not_online": 1.0, "unknown": 0.0}
    # no changes ever: the current status has held throughout
    assert coverage_hours([], "online", h(-30), h(0), h(24)) == {"online": 24.0, "not_online": 0.0, "unknown": 0.0}
    # the migration's starting row (previous unknown) 4 h into the window: the first 4 h are unknown
    rows = [_row(h(4), "online", None)]
    assert coverage_hours(rows, "online", h(-30), h(0), h(24)) == {"online": 20.0, "not_online": 0.0, "unknown": 4.0}
    # a change stamped earlier than the one recorded before it never reverses their order
    rows = [_row(h(10), "online", "offline"), _row(h(8), "offline", "online")]
    assert coverage_hours(rows, "offline", h(-30), h(0), h(24)) == {"online": 0.0, "not_online": 24.0, "unknown": 0.0}


# ---------- live-run report ----------

def _event(cam, at, kind, severity, feedback=None, latency=None):
    e = Event(organization_id=cam.organization_id, camera_id=cam.id, type=kind, severity=severity, occurred_at=at,
              feedback=feedback, meta_json={"latency": latency} if latency else {})
    db.session.add(e)
    return e


def test_live_run_report_matches_hand_worked_numbers(client, app):
    h, cam, agent, _ = _paired_camera(client, "run1@example.com")
    t0 = utcnow().replace(microsecond=0) - timedelta(hours=60)
    at = lambda n: t0 + timedelta(hours=n)
    c = db.session.get(Camera, cam.id)
    c.created_at = at(-10)
    c.status = "online"
    db.session.add_all([
        CameraStatusChange(organization_id=c.organization_id, camera_id=c.id, status="online", previous="offline", changed_at=at(-5)),
        CameraStatusChange(organization_id=c.organization_id, camera_id=c.id, status="offline", previous="online", changed_at=at(10)),
        CameraStatusChange(organization_id=c.organization_id, camera_id=c.id, status="online", previous="offline", changed_at=at(16)),
    ])
    for n, fb, ms in ((1, "down", 120.0), (2, "down", 80.0), (3, "down", 100.0), (4, "up", 90.0)):
        _event(c, at(n), "intrusion", "high", fb, {"process_ms": ms, "upload_delay_s": n / 10})
    _event(c, at(5), "loitering", "medium")                 # not rated yet
    _event(c, at(6), "line_cross", "low", "down")           # below the default alert level
    _event(c, at(7), "camera_health", "medium", "down")     # notices about the camera, not detections
    _event(c, at(7.5), "camera_dark_blocked", "high", "up")
    _event(c, at(-2), "intrusion", "high", "down")          # before the window
    _event(c, at(49), "intrusion", "high", "down")          # after the window
    db.session.commit()

    res = client.get(f"/api/accuracy/live-run?start={_iso(at(0))}&end={_iso(at(48))}", headers=h)
    assert res.status_code == 200
    body = res.get_json()
    cam_out = body["cameras"][0]
    # online 0-10 h and 16-48 h = 42 h; offline 10-16 h = 6 h
    assert (cam_out["online_hours"], cam_out["not_online_hours"], cam_out["unknown_status_hours"]) == (42.0, 6.0, 0.0)
    # alerts: 4 intrusion + 1 loitering; rated 1 correct, 3 wrong
    assert (cam_out["alerts"], cam_out["rated_correct"], cam_out["rated_wrong"], cam_out["unrated"]) == (5, 1, 3, 1)
    assert cam_out["precision"] == 0.25                    # 1 / (1 + 3)
    assert cam_out["false_alerts_per_day"] == 1.71         # 3 wrong / (42 h / 24) = 1.714...
    assert cam_out["health_notices"] == 2
    # camera notices get their own 👍/👎 figures (1 wrong, 1 correct), never mixed into detection precision
    assert cam_out["notice_ratings"] == {"alerts": 2, "rated_correct": 1, "rated_wrong": 1, "unrated": 0, "precision": 0.5}
    assert cam_out["gate_ready"] is False and cam_out["not_ready_because"] == ["1 alert(s) not yet rated"]
    assert cam_out["by_type"]["intrusion"] == {"alerts": 4, "rated_correct": 1, "rated_wrong": 3, "unrated": 0,
                                               "precision": 0.25, "false_alerts_per_day": 1.71}
    assert cam_out["by_type"]["loitering"]["precision"] is None
    assert set(body["by_type"]) == {"intrusion", "loitering"}
    # nearest-rank percentiles of 80, 90, 100, 120 ms
    assert body["latency"]["process_ms"] == {"n": 4, "p50": 90.0, "p95": 120.0}
    assert body["latency"]["notify_delay_s"] == {"n": 0, "p50": None, "p95": None}
    assert body["totals"] == {"alerts": 5, "unrated": 1}

    low = client.get(f"/api/accuracy/live-run?start={_iso(at(0))}&end={_iso(at(48))}&min_severity=low", headers=h).get_json()
    assert low["cameras"][0]["alerts"] == 6 and low["cameras"][0]["rated_wrong"] == 4

    # every alert rated and 24 h online: ready for the gate
    Event.query.filter_by(camera_id=c.id, type="loitering").first().feedback = "up"
    db.session.commit()
    ready = client.get(f"/api/accuracy/live-run?start={_iso(at(0))}&end={_iso(at(48))}", headers=h).get_json()["cameras"][0]
    assert ready["gate_ready"] is True and ready["not_ready_because"] is None and ready["precision"] == 0.4
    short = client.get(f"/api/accuracy/live-run?start={_iso(at(0))}&end={_iso(at(20))}", headers=h).get_json()["cameras"][0]
    assert short["online_hours"] == 14.0 and short["gate_ready"] is False
    assert short["not_ready_because"] == ["online 14.0 h of the 24 h needed"]


def test_live_run_ignores_future_hours_other_shops_and_bad_input(client, app):
    h, cam, _, _ = _paired_camera(client, "run2@example.com")
    other_h, other_cam, _, _ = _paired_camera(client, "run3@example.com")
    now = utcnow()
    _event(db.session.get(Camera, other_cam.id), now - timedelta(hours=1), "intrusion", "high", "down")
    db.session.commit()

    future = client.get(f"/api/accuracy/live-run?start={_iso(now - timedelta(hours=2))}&end={_iso(now + timedelta(days=3))}", headers=h)
    assert future.status_code == 200
    body = future.get_json()
    assert body["window"]["hours"] <= 2.01                 # the window stops at now
    assert [c["camera_id"] for c in body["cameras"]] == [cam.id]
    assert body["totals"]["alerts"] == 0                   # the other shop's alert is not counted

    bad = [f"/api/accuracy/live-run", f"/api/accuracy/live-run?start=yesterday",
           f"/api/accuracy/live-run?start={_iso(now)}&end={_iso(now - timedelta(hours=1))}",
           f"/api/accuracy/live-run?start={_iso(now - timedelta(days=40))}",
           f"/api/accuracy/live-run?start={_iso(now - timedelta(hours=3))}&min_severity=urgent"]
    for url in bad:
        assert client.get(url, headers=h).status_code == 400, url
    assert client.get(f"/api/accuracy/live-run?start={_iso(now - timedelta(hours=3))}").status_code == 401


def test_flask_db_commands_are_detected_with_options_first():
    assert is_flask_db_command(["flask", "db", "upgrade"])
    assert is_flask_db_command(["flask", "--app", "backend.app:create_app", "db", "upgrade"])
    assert is_flask_db_command(["python -m flask", "-A", "x", "--debug", "db", "check"])
    assert not is_flask_db_command(["flask", "run"])
    assert not is_flask_db_command(["pytest", "tests/"])
    assert not is_flask_db_command(["gunicorn"])
