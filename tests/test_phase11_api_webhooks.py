"""Phase 11: public read-only API with scoped keys, and signed webhooks (delivery, retries, address safety)."""

import json
import socket
import threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from backend.app import webhooks
from backend.app.extensions import db
from backend.app.models import ApiKey, AuditLog, Event, WebhookDelivery, utcnow
from tests.test_phase2_live_run import _iso, _paired_camera, _register


class _Receiver:
    """A local HTTP server that records what CamTrack sends and answers with the next queued status."""

    def __init__(self):
        self.got, self.codes = [], []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                outer.got.append((dict(self.headers), body, self.path))
                code = outer.codes.pop(0) if outer.codes else 200
                self.send_response(code)
                if code in (301, 302):
                    self.send_header("Location", "http://127.0.0.1:1/elsewhere")
                self.end_headers()

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}/hook?x=1"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()


@pytest.fixture()
def receiver():
    r = _Receiver()
    yield r
    r.close()


def _event(client, ak, cam, kind="intrusion", sev="high", when=None, meta=None):
    res = client.post("/api/edge/events", headers=ak, json={
        "camera_id": cam.id, "type": kind, "severity": sev, "occurred_at": _iso(when or utcnow()),
        "meta_json": meta or {}})
    assert res.status_code == 201, res.get_json()
    return res.get_json()["event"]["id"]


def _key(client, h, scopes, name="Partner app"):
    res = client.post("/api/integrations/keys", headers=h, json={"name": name, "scopes": scopes})
    assert res.status_code == 201, res.get_json()
    return res.get_json()


# ---------- keys and scopes ----------

def test_keys_are_shown_once_scoped_revocable_and_tenant_isolated(client, app):
    h, cam, _, ak = _paired_camera(client, "api1@example.com")
    h2, cam2, _, ak2 = _paired_camera(client, "api2@example.com")
    e1 = _event(client, ak, cam, meta={"zone_name": "Back door", "plate": "TN45AB1234", "plate_norm": "TN45AB1234"})
    _event(client, ak2, cam2)

    made = _key(client, h, ["events:read"])
    secret = made["secret"]
    assert secret.startswith(made["key"]["prefix"] + "_")
    row = db.session.get(ApiKey, made["key"]["id"])
    assert secret not in json.dumps(row.to_dict()) and row.key_hash != secret and len(row.key_hash) == 64
    listed = client.get("/api/integrations", headers=h).get_json()
    assert secret not in json.dumps(listed) and listed["keys"][0]["prefix"] == made["key"]["prefix"]
    assert AuditLog.query.filter_by(action="API_KEY_CREATE").count() == 1

    bearer = {"Authorization": f"Bearer {secret}"}
    out = client.get("/api/v1/events", headers=bearer).get_json()
    assert [e["id"] for e in out["events"]] == [e1]  # only this shop's events
    ev = out["events"][0]
    assert ev["details"]["zone_name"] == "Back door"  # plates never leave through the API
    assert not {"plate", "plate_norm", "plate_display"} & set(ev["details"])
    assert "TN45AB1234" not in json.dumps(out) and "snapshot_url" not in ev and "rtsp" not in json.dumps(out)
    assert ev["site"]["name"] == "Shop" and ev["app_path"] == f"/events?event={e1}"

    assert client.get("/api/v1/cameras", headers=bearer).status_code == 403  # scope not granted
    assert client.get("/api/v1/events").status_code == 401
    assert client.get("/api/v1/events", headers={"Authorization": f"Bearer {secret}x"}).status_code == 401
    assert client.get("/api/v1/events", headers={"Authorization": "Bearer ctk_00000000_nope"}).status_code == 401

    # managers and installers cannot make keys; the other shop cannot revoke this one
    client.post("/api/users/invite", headers=h, json={"name": "M", "email": "m1@example.com",
                                                       "password": "password123", "role": "manager"})
    mh = {"Authorization": "Bearer " + client.post("/api/auth/login", json={
        "email": "m1@example.com", "password": "password123"}).get_json()["access_token"]}
    assert client.post("/api/integrations/keys", headers=mh, json={"name": "x", "scopes": ["events:read"]}).status_code == 403
    assert client.delete(f"/api/integrations/keys/{row.id}", headers=h2).status_code == 404

    assert client.delete(f"/api/integrations/keys/{row.id}", headers=h).get_json()["key"]["revoked"] is True
    assert client.get("/api/v1/events", headers=bearer).status_code == 401
    assert client.post("/api/integrations/keys", headers=h, json={"name": "x", "scopes": ["admin"]}).status_code == 400


def test_event_polling_cursor_cameras_and_daily_counts_match_the_event_log(client, app):
    h, cam, _, ak = _paired_camera(client, "api3@example.com")
    secret = _key(client, h, ["events:read", "cameras:read", "reports:read"])["secret"]
    bearer = {"Authorization": f"Bearer {secret}"}
    # 2026-12-20 in IST is 2026-12-19T18:30Z .. 2026-12-20T18:30Z
    times = [datetime(2026, 12, 19, 18, 29), datetime(2026, 12, 19, 18, 30), datetime(2026, 12, 20, 9, 0),
             datetime(2026, 12, 20, 18, 29), datetime(2026, 12, 20, 18, 30)]
    kinds = ["intrusion", "intrusion", "loitering", "after_hours_motion", "intrusion"]
    ids = [_event(client, ak, cam, k, "high" if k == "intrusion" else "medium", t) for k, t in zip(kinds, times)]

    page1 = client.get("/api/v1/events?limit=2", headers=bearer).get_json()
    assert [e["id"] for e in page1["events"]] == ids[:2] and page1["has_more"] is True
    page2 = client.get(f"/api/v1/events?limit=10&since_id={page1['next_since_id']}", headers=bearer).get_json()
    assert [e["id"] for e in page2["events"]] == ids[2:] and page2["has_more"] is False
    assert [e["id"] for e in client.get("/api/v1/events?type=loitering", headers=bearer).get_json()["events"]] == [ids[2]]
    assert client.get("/api/v1/events?limit=9999", headers=bearer).status_code == 400

    day = client.get("/api/v1/reports/daily?date=2026-12-20", headers=bearer).get_json()
    start, end = datetime(2026, 12, 19, 18, 30), datetime(2026, 12, 20, 18, 30)
    log = Event.query.filter(Event.organization_id == cam.organization_id, Event.occurred_at >= start,
                             Event.occurred_at < end).all()
    assert day["events_total"] == len(log) == 3
    assert day["by_type"] == {"after_hours_motion": 1, "intrusion": 1, "loitering": 1}
    assert day["timezone"] == "Asia/Kolkata"

    cams = client.get("/api/v1/cameras", headers=bearer).get_json()["cameras"]
    assert cams == [{"id": cam.id, "site_id": cam.site_id, "name": "Door", "status": cams[0]["status"],
                     "last_seen_at": cams[0]["last_seen_at"], "health": cams[0]["health"]}]
    assert [x["name"] for x in client.get("/api/v1/sites", headers=bearer).get_json()["sites"]] == ["Main Site", "Shop"]


def test_api_rate_limit_per_key(client, app):
    app.config["PUBLIC_API_RATE_PER_MIN"] = 3
    h, *_ = _paired_camera(client, "api4@example.com")
    bearer = {"Authorization": "Bearer " + _key(client, h, ["cameras:read"])["secret"]}
    codes = [client.get("/api/v1/sites", headers=bearer).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


# ---------- webhooks ----------

def test_webhook_is_signed_delivered_and_verifiable(client, app, receiver):
    app.config["WEBHOOK_ALLOW_PRIVATE"] = True
    h, cam, _, ak = _paired_camera(client, "wh1@example.com")
    made = client.post("/api/integrations/webhooks", headers=h, json={
        "url": receiver.url, "event_types": ["intrusion"], "min_severity": "medium"}).get_json()
    secret = made["secret"]
    assert secret.startswith("whsec_") and secret not in json.dumps(client.get("/api/integrations", headers=h).get_json())

    eid = _event(client, ak, cam, "intrusion", "high", meta={"plate": "KA01AB1234"})
    _event(client, ak, cam, "loitering", "high")      # type not chosen
    _event(client, ak, cam, "intrusion", "low")       # below the chosen severity
    assert WebhookDelivery.query.count() == 1
    assert webhooks.dispatch_due() == 1
    assert len(receiver.got) == 1
    headers, body, path = receiver.got[0]
    assert path == "/hook?x=1"
    assert webhooks.verify_signature(secret, body, headers["X-CamTrack-Signature"])
    assert not webhooks.verify_signature(secret, body + b" ", headers["X-CamTrack-Signature"])
    assert not webhooks.verify_signature("whsec_wrong", body, headers["X-CamTrack-Signature"])
    msg = json.loads(body)
    assert msg["type"] == "event.created" and msg["data"]["id"] == eid and "KA01AB1234" not in body.decode()
    assert headers["X-CamTrack-Delivery"] == msg["id"]
    row = WebhookDelivery.query.one()
    assert (row.status, row.attempts, row.last_status_code) == ("delivered", 1, 200)

    # the test button sends one signed test message
    res = client.post(f"/api/integrations/webhooks/{made['webhook']['id']}/test", headers=h).get_json()
    assert res["delivery"]["status"] == "delivered" and json.loads(receiver.got[1][1])["type"] == "test"


def test_signature_rejects_old_messages():
    body = b'{"a":1}'
    header = webhooks.sign("whsec_x", body, ts=1_000_000)
    assert webhooks.verify_signature("whsec_x", body, header, now=1_000_100)
    assert not webhooks.verify_signature("whsec_x", body, header, now=1_000_000 + 301)
    assert not webhooks.verify_signature("whsec_x", body, "garbage")


def test_failed_webhooks_retry_with_backoff_then_stop(client, app, receiver):
    app.config["WEBHOOK_ALLOW_PRIVATE"] = True
    h, cam, _, ak = _paired_camera(client, "wh2@example.com")
    client.post("/api/integrations/webhooks", headers=h, json={"url": receiver.url})
    _event(client, ak, cam)
    receiver.codes = [500, 302, 503, 500, 500, 500]
    now = utcnow()
    gaps = []
    for _ in range(6):
        row = WebhookDelivery.query.one()
        assert webhooks.dispatch_due(now=row.next_attempt_at) == 1
        row = WebhookDelivery.query.one()
        if row.next_attempt_at:
            gaps.append(round((row.next_attempt_at - now).total_seconds()))
            now = row.next_attempt_at
    row = WebhookDelivery.query.one()
    assert gaps == [60, 300, 1800, 7200, 21600]
    assert (row.status, row.attempts, row.last_status_code) == ("failed", 6, 500)
    assert len(receiver.got) == 6  # the 302 was not followed
    assert webhooks.dispatch_due(now=now + timedelta(days=1)) == 0


def test_webhook_addresses_inside_private_networks_are_refused(client, app):
    h, *_ = _paired_camera(client, "wh3@example.com")
    for url in ["http://example.com/x", "https://127.0.0.1/x", "https://10.1.2.3/x", "https://169.254.169.254/latest",
                "https://[::1]/x", "https://user:pw@example.com/x", "https://192.168.1.10/hook", "ftp://example.com"]:
        res = client.post("/api/integrations/webhooks", headers=h, json={"url": url})
        assert res.status_code == 400, url
        assert res.get_json()["reason_code"] == "UNSAFE_WEBHOOK_URL"

    def resolves_to(ip):
        return lambda host, port, type=0: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    with app.test_request_context():
        assert webhooks.check_url("https://hooks.example.com/a", resolver=resolves_to("93.184.216.34"))[4] == "93.184.216.34"
        for ip in ("10.0.0.5", "127.0.0.1", "100.64.0.1", "172.16.0.1"):  # a public name that points inside
            with pytest.raises(webhooks.UnsafeAddress):
                webhooks.check_url("https://hooks.example.com/a", resolver=resolves_to(ip))
    # checked again at send time: an address saved under a dev setting is not sent to once it is off
    app.config["WEBHOOK_ALLOW_PRIVATE"] = True
    hook = client.post("/api/integrations/webhooks", headers=h, json={"url": "http://127.0.0.1:9/x"}).get_json()
    app.config["WEBHOOK_ALLOW_PRIVATE"] = False
    res = client.post(f"/api/integrations/webhooks/{hook['webhook']['id']}/test", headers=h).get_json()
    assert res["delivery"]["status"] == "failed" and "https" in res["delivery"]["last_error"]


def test_only_the_owner_manages_webhooks(client, app):
    h = _register(client, "wh4@example.com")
    client.post("/api/users/invite", headers=h, json={"name": "M", "email": "m4@example.com",
                                                       "password": "password123", "role": "manager"})
    mh = {"Authorization": "Bearer " + client.post("/api/auth/login", json={
        "email": "m4@example.com", "password": "password123"}).get_json()["access_token"]}
    assert client.get("/api/integrations", headers=mh).status_code == 403
    assert client.post("/api/integrations/webhooks", headers=mh, json={"url": "https://example.com"}).status_code == 403


# ---------- webhooks never hold up alerts ----------

def test_the_alert_sender_never_waits_on_webhooks(app, monkeypatch):
    from backend.app import alerts

    def boom(*a, **k):
        raise AssertionError("the alert sender ran webhook sends")

    rounds = []
    monkeypatch.setattr(webhooks, "dispatch_due", boom)
    monkeypatch.setattr(alerts, "dispatch_pending", lambda *a, **k: rounds.append(1) or 0)
    with app.app_context():
        alerts.alert_round()
    assert rounds == [1]

    # Webhooks run on their own thread: while a webhook send is stuck, that thread is busy, not the alert thread.
    stuck, release = threading.Event(), threading.Event()

    def slow_round(*a, **k):
        stuck.set()
        release.wait(10)
        return 0

    monkeypatch.setattr(webhooks, "dispatch_due", slow_round)
    webhooks.stop_worker()
    webhooks.start_worker(app, every_s=0.05)
    try:
        assert stuck.wait(5)
        names = {t.name for t in threading.enumerate()}
        assert "webhook-worker" in names
        assert threading.current_thread().name != "webhook-worker"
        with app.app_context():
            alerts.alert_round()  # finishes at once while a webhook is stuck
        assert rounds == [1, 1]
    finally:
        release.set()
        webhooks.stop_worker()
    assert "webhook-worker" not in {t.name for t in threading.enumerate()}


def test_one_webhook_round_stops_after_its_time_budget(client, app, monkeypatch):
    app.config["WEBHOOK_ALLOW_PRIVATE"] = True
    h, cam, _, ak = _paired_camera(client, "wh-budget@example.com")
    client.post("/api/integrations/webhooks", headers=h, json={"url": "http://127.0.0.1:9/hook"})
    for _ in range(5):
        _event(client, ak, cam)
    clock = [0.0]
    monkeypatch.setattr(webhooks, "_clock", lambda: clock[0])

    def slow(url, body, headers):  # each send "takes" 10 s of the 15 s budget
        clock[0] += 10
        return 200, None

    assert webhooks.dispatch_due(sender=slow) == 2  # 0 s: send, 10 s: send, 20 s: over budget, stop
    rows = WebhookDelivery.query.order_by(WebhookDelivery.id).all()
    assert [r.status for r in rows] == ["delivered"] * 2 + ["pending"] * 3
    assert [r.attempts for r in rows[2:]] == [0, 0, 0]  # the rest were not touched; they go next round
    assert webhooks.dispatch_due(sender=slow, budget_s=60) == 3
    assert {r.status for r in WebhookDelivery.query.all()} == {"delivered"}
