"""Phase 12 billing: Razorpay Subscriptions end to end against a local stand-in for Razorpay's API.

The stand-in is a real HTTP server on 127.0.0.1 that answers like the documented endpoints, so these tests cover the
HTTP calls, Basic auth, signatures and webhooks. They count as unit tests (MASTER_PLAN: mocks and relays are not
real-service evidence); the real test-mode run is scripts/razorpay_test_mode_check.py with the owner's test keys.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from backend.app.extensions import db
from backend.app.models import AuditLog, BillingEvent, Subscription

KEY_ID, KEY_SECRET, HOOK_SECRET = "rzp_test_localstandin", "local-secret", "local-webhook-secret"
PLANS = [{"key": "per_camera", "name": "Per camera", "razorpay_plan_id": "plan_LocalTest1", "inr_per_camera": 450,
          "period": "monthly", "total_count": 12, "notes": "Billed monthly"}]


class FakeRazorpay:
    """Answers POST /v1/subscriptions and /v1/subscriptions/:id/cancel; records every call."""

    def __init__(self):
        self.calls, self.subs, self.n = [], {}, 0
        fake = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                auth = self.headers.get("Authorization", "")
                fake.calls.append((self.path, body, auth))
                if auth != "Basic " + base64.b64encode(f"{KEY_ID}:{KEY_SECRET}".encode()).decode():
                    return self._send(401, {"error": {"description": "Authentication failed"}})
                if self.path == "/v1/subscriptions":
                    if body.get("plan_id") != "plan_LocalTest1":
                        return self._send(400, {"error": {"description": "The id provided does not exist"}})
                    fake.n += 1
                    sid = f"sub_Local{fake.n:04d}"
                    fake.subs[sid] = {"id": sid, "entity": "subscription", "plan_id": body["plan_id"], "status": "created",
                                      "quantity": body["quantity"], "total_count": body["total_count"],
                                      "notes": body.get("notes"), "short_url": f"https://rzp.io/i/{sid}"}
                    return self._send(200, fake.subs[sid])
                if self.path.endswith("/cancel"):
                    sid = self.path.split("/")[3]
                    sub = fake.subs[sid]
                    sub["status"] = "cancelled" if not body.get("cancel_at_cycle_end") else sub["status"]
                    return self._send(200, sub)
                return self._send(404, {"error": {"description": "not found"}})

            def _send(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"


@pytest.fixture()
def rzp(app):
    fake = FakeRazorpay()
    app.config.update(RAZORPAY_KEY_ID=KEY_ID, RAZORPAY_KEY_SECRET=KEY_SECRET, RAZORPAY_WEBHOOK_SECRET=HOOK_SECRET,
                      RAZORPAY_API_BASE=fake.base, BILLING_PLANS=json.dumps(PLANS))
    yield fake
    fake.server.shutdown()


def _owner(client, email="bill@example.com"):
    r = client.post("/api/auth/register", json={"organization_name": "Bill Shop", "name": "O", "email": email,
                                                 "password": "password123"}).get_json()
    return r, {"Authorization": f"Bearer {r['access_token']}"}


def _hook(client, event, entity, event_id, created_at=None, secret=HOOK_SECRET):
    body = json.dumps({"entity": "event", "event": event, "created_at": created_at or int(time.time()),
                       "payload": {"subscription": {"entity": entity}}}).encode()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post("/api/billing/razorpay/webhook", data=body, content_type="application/json",
                       headers={"X-Razorpay-Signature": sig, "x-razorpay-event-id": event_id})


def test_no_prices_without_the_owners_plans(app, client):
    app.config.update(BILLING_PLANS="")
    d = client.get("/api/billing/plans").get_json()
    assert d == {"prices_set": False, "plans": [], "currency": "INR", "per": "camera",
                 "detail": "Prices not set yet. Ask CamTrack for a quote.", "test_mode": False}
    app.config.update(BILLING_PLANS=json.dumps([{"key": "x", "name": "No price", "razorpay_plan_id": "plan_1",
                                                  "period": "monthly", "total_count": 12}, {"key": "y"}]))
    assert client.get("/api/billing/plans").get_json()["plans"] == []  # malformed entries are skipped, not guessed


def test_full_subscription_lifecycle(app, client, rzp):
    reg, h = _owner(client)
    org_id = reg["user"]["organization_id"]
    plans = client.get("/api/billing/plans").get_json()
    assert plans["prices_set"] and plans["test_mode"] and "razorpay_plan_id" not in plans["plans"][0]

    r = client.post("/api/billing/subscribe", headers=h, json={"plan_key": "per_camera", "cameras": 3})
    assert r.status_code == 201, r.get_json()
    sub_id = r.get_json()["subscription"]["razorpay_subscription_id"]
    assert r.get_json()["pay_url"] == f"https://rzp.io/i/{sub_id}"
    path, body, _ = rzp.calls[-1]
    assert path == "/v1/subscriptions" and body == {"plan_id": "plan_LocalTest1", "total_count": 12, "quantity": 3,
                                                    "customer_notify": 1,
                                                    "notes": {"organization_id": str(org_id), "plan_key": "per_camera"}}
    assert client.post("/api/billing/subscribe", headers=h, json={"plan_key": "per_camera", "cameras": 2}).status_code == 409

    # Checkout success: the signature is checked against OUR stored subscription id
    pay = "pay_Local0001"
    good = hmac.new(KEY_SECRET.encode(), f"{pay}|{sub_id}".encode(), hashlib.sha256).hexdigest()
    other = hmac.new(KEY_SECRET.encode(), f"{pay}|sub_SomeoneElse".encode(), hashlib.sha256).hexdigest()
    bad = client.post("/api/billing/verify-payment", headers=h, json={"razorpay_payment_id": pay,
                                                                      "razorpay_subscription_id": "sub_SomeoneElse",
                                                                      "razorpay_signature": other})
    assert bad.status_code == 400
    ok = client.post("/api/billing/verify-payment", headers=h, json={"razorpay_payment_id": pay,
                                                                     "razorpay_subscription_id": sub_id,
                                                                     "razorpay_signature": good})
    assert ok.status_code == 200 and ok.get_json()["subscription"]["status"] == "authenticated"

    t0 = int(time.time())
    ent = {"id": sub_id, "status": "active", "quantity": 3, "current_start": t0, "current_end": t0 + 30 * 86400}
    assert _hook(client, "subscription.activated", ent, "evt_1", t0).get_json()["status"] == "active"
    assert _hook(client, "subscription.activated", ent, "evt_1", t0).get_json()["duplicate"] is True
    assert BillingEvent.query.count() == 1

    # out of order: an older "pending" arrives after a newer "charged"
    assert _hook(client, "subscription.charged", {**ent, "status": "active"}, "evt_3", t0 + 20).get_json()["status"] == "active"
    late = _hook(client, "subscription.pending", {**ent, "status": "pending"}, "evt_2", t0 + 10).get_json()
    assert late["applied"] is False and late["status"] == "active"

    s = client.get("/api/billing/subscription", headers=h).get_json()
    assert s["subscription"]["status"] == "active" and s["subscription"]["quantity"] == 3 and s["enforced"] is False

    r = client.post("/api/billing/cancel", headers=h)
    assert r.status_code == 200 and rzp.calls[-1][1] == {"cancel_at_cycle_end": 1}
    assert _hook(client, "subscription.cancelled", {**ent, "status": "cancelled"}, "evt_4", t0 + 40).get_json()["status"] == "cancelled"
    # a replayed old "activated" with a new event id can never bring a finished subscription back
    assert _hook(client, "subscription.activated", ent, "evt_5", t0 + 50).get_json()["status"] == "cancelled"
    actions = [a.action for a in AuditLog.query.filter_by(organization_id=org_id).all()]
    assert {"SUBSCRIPTION_CREATED", "PAYMENT_VERIFIED", "PAYMENT_SIGNATURE_BAD", "RAZORPAY_EVENT",
            "SUBSCRIPTION_CANCEL_REQUESTED"} <= set(actions)


def test_webhooks_must_be_signed_and_only_touch_our_subscriptions(app, client, rzp):
    reg, h = _owner(client, "hook@example.com")
    sub_id = client.post("/api/billing/subscribe", headers=h, json={"plan_key": "per_camera", "cameras": 1}).get_json()[
        "subscription"]["razorpay_subscription_id"]
    assert _hook(client, "subscription.activated", {"id": sub_id, "status": "active"}, "e1", secret="wrong").status_code == 401
    r = client.post("/api/billing/razorpay/webhook", data=b"{}", content_type="application/json")
    assert r.status_code == 401
    r = _hook(client, "subscription.activated", {"id": "sub_NotOurs", "status": "active",
                                                  "notes": {"organization_id": str(reg["user"]["organization_id"])}}, "e2")
    assert r.get_json()["ignored"] == "unknown subscription"
    assert Subscription.query.one().status == "created"
    assert _hook(client, "payment.captured", {"id": sub_id}, "e3").get_json()["ignored"] == "not a subscription event"
    app.config.update(RAZORPAY_WEBHOOK_SECRET="")
    assert _hook(client, "subscription.activated", {"id": sub_id, "status": "active"}, "e4").status_code == 503


def test_camera_limit_applies_only_when_enforced(app, client, rzp):
    reg, h = _owner(client, "limit@example.com")
    site = client.post("/api/sites", headers=h, json={"name": "S"}).get_json()
    add = lambda n: client.post("/api/cameras", headers=h, json={"site_id": site["id"], "name": n,  # noqa: E731
                                                                 "rtsp_url": "rtsp://192.168.1.20/s"})
    assert add("c1").status_code == 201  # not enforced: no limit (the default)
    app.config.update(BILLING_ENFORCE="true", BILLING_FREE_CAMERAS="1")
    r = add("c2")
    assert r.status_code == 403 and r.get_json()["reason_code"] == "PLAN_CAMERA_LIMIT" and r.get_json()["limit"] == 1
    sub_id = client.post("/api/billing/subscribe", headers=h, json={"plan_key": "per_camera", "cameras": 2}).get_json()[
        "subscription"]["razorpay_subscription_id"]
    assert add("c2").status_code == 403  # created but not paid
    _hook(client, "subscription.activated", {"id": sub_id, "status": "active", "quantity": 2}, "lim1")
    assert add("c2").status_code == 201
    assert add("c3").status_code == 403
    _hook(client, "subscription.halted", {"id": sub_id, "status": "halted"}, "lim2", int(time.time()) + 5)
    assert client.get("/api/billing/subscription", headers=h).get_json()["camera_limit"] == 1


def test_razorpay_errors_and_missing_keys_are_plain(app, client, rzp):
    reg, h = _owner(client, "err@example.com")
    assert client.post("/api/billing/subscribe", headers=h, json={"plan_key": "nope", "cameras": 1}).status_code == 400
    for bad in (0, 501, "x", None):
        assert client.post("/api/billing/subscribe", headers=h, json={"plan_key": "per_camera", "cameras": bad}).status_code == 400
    app.config.update(RAZORPAY_KEY_SECRET="wrong")
    r = client.post("/api/billing/subscribe", headers=h, json={"plan_key": "per_camera", "cameras": 1})
    assert r.status_code == 502 and "Authentication failed" in r.get_json()["error"]
    app.config.update(RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="")
    r = client.post("/api/billing/subscribe", headers=h, json={"plan_key": "per_camera", "cameras": 1})
    assert r.status_code == 503 and r.get_json()["reason_code"] == "BILLING_NOT_CONFIGURED"
    app.config.update(RAZORPAY_KEY_ID=KEY_ID, RAZORPAY_KEY_SECRET=KEY_SECRET, RAZORPAY_API_BASE="http://127.0.0.1:9")
    r = client.post("/api/billing/subscribe", headers=h, json={"plan_key": "per_camera", "cameras": 1})
    assert r.status_code == 502 and "Could not reach Razorpay" in r.get_json()["error"]
    assert Subscription.query.count() == 0
    db.session.remove()
