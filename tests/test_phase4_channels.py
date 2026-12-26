"""Phase 4: the three channels, against the published standard and local fake servers over real HTTP.

- Web push encryption is checked byte for byte against the worked example in RFC 8291 Appendix A, and the
  VAPID header's ES256 signature is verified with the public key it carries (RFC 8292).
- Telegram is sent to a local HTTP server that answers like the Bot API (core.telegram.org/bots/api), so the
  real request bodies (multipart photo + caption, document clip) are checked. This is not delivery to a phone.
- Web push is sent to a local push service that decrypts the message with the browser's private key.
- Email uses a stand-in for smtplib.SMTP and checks the message built.
"""

import base64
import json
import threading
from email import message_from_bytes
from email.policy import default as email_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend.app import alerts, channels, webpush
from backend.app.extensions import db
from backend.app.models import AlertChannel, AlertDelivery, AlertRule, Camera, Event, Site
from edge_core.crypto import encrypt_secret

TOKEN = "123456789:AAH-test_token_value_ABCDEFGHIJKLMNOP"

# RFC 8291 Appendix A
RFC = {
    "plaintext": "V2hlbiBJIGdyb3cgdXAsIEkgd2FudCB0byBiZSBhIHdhdGVybWVsb24",
    "as_private": "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw",
    "as_public": "BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8",
    "ua_private": "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94",
    "ua_public": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
    "salt": "DGv6ra1nlYgDCS1FRnbzlw",
    "auth": "BTBZMqHH6r4Tts7J_aSIgg",
    "cek": "oIhVW04MRdy2XN9CiKLxTg",
    "nonce": "4h_95klXJ5E_qnoN",
    "header": "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8",
    "ciphertext": "8pfeW0KbunFT06SuDKoJH9Ql87S1QUrdirN6GcG7sFz1y1sqLgVi1VhjVkHsUoEsbI_0LpXMuGvnzQ",
}
d = webpush.b64url_decode


# -- RFC 8291 / 8292 --------------------------------------------------------------------------------------------
def test_web_push_encryption_matches_rfc_8291_example():
    as_priv = webpush.private_key_from_b64(RFC["as_private"])
    cek, nonce = webpush.derive_keys(as_priv, d(RFC["ua_public"]), d(RFC["auth"]), d(RFC["salt"]))
    assert (cek, nonce) == (d(RFC["cek"]), d(RFC["nonce"]))
    body = webpush.encrypt(d(RFC["plaintext"]), RFC["ua_public"], RFC["auth"], as_priv, d(RFC["salt"]))
    assert body == d(RFC["header"]) + d(RFC["ciphertext"])
    assert len(body) == 144  # RFC 8291 section 5 sends this as Content-Length: 145 with a 1-byte longer key id field


def _decrypt(body: bytes, ua_private_b64: str, auth_b64: str) -> bytes:
    """What a browser does with a push message (RFC 8291 section 3 from the receiving side)."""
    salt, keyid = body[:16], body[21:21 + body[20]]
    ua_priv = webpush.private_key_from_b64(ua_private_b64)
    ua_pub = ua_priv.public_key().public_bytes(serialization.Encoding.X962,
                                               serialization.PublicFormat.UncompressedPoint)
    sender = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), keyid)
    import hashlib
    import hmac
    h = lambda k, m: hmac.new(k, m, hashlib.sha256).digest()  # noqa: E731
    ikm = h(h(d(auth_b64), ua_priv.exchange(ec.ECDH(), sender)), b"WebPush: info\x00" + ua_pub + keyid + b"\x01")
    prk = h(salt, ikm)
    plain = AESGCM(h(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]).decrypt(
        h(prk, b"Content-Encoding: nonce\x00\x01")[:12], body[21 + body[20]:], None)
    return plain.rstrip(b"\x00")[:-1]  # drop padding and the 0x02 delimiter


def test_fresh_key_message_decrypts_like_a_browser():
    msg = json.dumps({"title": "x" * 300}).encode()
    body = webpush.encrypt(msg, RFC["ua_public"], RFC["auth"])
    assert _decrypt(body, RFC["ua_private"], RFC["auth"]) == msg
    with pytest.raises(ValueError):
        webpush.encrypt(b"x" * (webpush.MAX_PLAINTEXT + 1), RFC["ua_public"], RFC["auth"])


def _verify_vapid(header: str, endpoint_origin: str) -> dict:
    assert header.startswith("vapid t=")
    token, key = header[len("vapid t="):].split(", k=")
    head_b64, claims_b64, sig_b64 = token.split(".")
    assert json.loads(d(head_b64)) == {"typ": "JWT", "alg": "ES256"}
    sig = d(sig_b64)
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), d(key))
    pub.verify(encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")),
               f"{head_b64}.{claims_b64}".encode(), ec.ECDSA(hashes.SHA256()))  # raises if the signature is bad
    claims = json.loads(d(claims_b64))
    assert claims["aud"] == endpoint_origin
    return claims


def test_vapid_header_is_signed_for_the_push_service_origin():
    key = webpush.new_vapid_private_key()
    hdr = webpush.vapid_header("https://fcm.googleapis.com/fcm/send/abc", key, "mailto:ops@example.com", now=1000)
    claims = _verify_vapid(hdr, "https://fcm.googleapis.com")
    assert claims["sub"] == "mailto:ops@example.com" and claims["exp"] == 1000 + 12 * 3600  # RFC 8292: at most 24 h
    assert hdr.endswith("k=" + webpush.vapid_public_key(key))


# -- local fake servers -----------------------------------------------------------------------------------------
class FakeServer:
    """A local HTTP server; `answers` holds (status, json) per request, the last one repeats."""

    def __init__(self, answers):
        self.requests, self.answers = [], list(answers)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
                status, payload = outer.answers.pop(0) if len(outer.answers) > 1 else outer.answers[0]
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST  # noqa: N815

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _form_fields(req) -> dict:
    ctype = req["headers"]["Content-Type"]
    msg = message_from_bytes(f"Content-Type: {ctype}\r\n\r\n".encode() + req["body"], policy=email_policy)
    out = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        out[name] = part.get_content() if part.get_filename() is None else (part.get_filename(), part.get_payload(decode=True))
    return out


def _shop(client, app):
    res = client.post("/api/auth/register", json={"organization_name": "Shop", "name": "O", "email": "o@x.com",
                                                   "password": "password123"}).get_json()
    org_id = res["organization"]["id"]
    site = Site.query.filter_by(organization_id=org_id).first()
    cam = Camera(organization_id=org_id, site_id=site.id, name="Back door", rtsp_url_encrypted="x",
                 rtsp_url_masked="rtsp://***@h/")
    db.session.add(cam)
    db.session.commit()
    return {"Authorization": f"Bearer {res['access_token']}"}, org_id, cam


def _event_with_evidence(app, org_id, cam, snapshot=b"\xff\xd8jpeg-bytes\xff\xd9", clip=b"\x1aE\xdf\xa3webm-bytes"):
    storage, key = app.config["STORAGE"], app.config["FERNET_KEY"]
    snap = storage.save_encrypted_bytes(f"org_{org_id}/snapshots/t.jpg.enc", snapshot, key)
    clip_path = storage.save_encrypted_bytes(f"org_{org_id}/clips/t.webm.enc", clip, key)
    evt = Event(organization_id=org_id, camera_id=cam.id, type="intrusion", severity="high",
                occurred_at=alerts.utcnow(), snapshot_path=snap, clip_path=clip_path, meta_json={})
    db.session.add(evt)
    db.session.flush()
    return evt


# -- Telegram ---------------------------------------------------------------------------------------------------
def test_telegram_gets_photo_with_rule_and_clip_as_document(client, app):
    fake = FakeServer([(200, {"ok": True, "result": {"message_id": 501}})])
    try:
        app.config.update(TELEGRAM_API_BASE=fake.url, PUBLIC_APP_URL="https://app.example")
        _, org_id, cam = _shop(client, app)
        db.session.add(AlertChannel(organization_id=org_id, type="telegram", min_severity="low", config_json={
            "chat_id": "777", "bot_token_encrypted": encrypt_secret(TOKEN, app.config["FERNET_KEY"])}))
        db.session.add(AlertRule(organization_id=org_id, name="Back door after hours", event_types=["intrusion"],
                                 camera_ids=[], zone_ids=[], channel_ids=[], schedule_json={}))
        db.session.commit()
        evt = _event_with_evidence(app, org_id, cam)
        alerts.evaluate_event(evt)
        db.session.commit()
        alerts.dispatch_pending()
        assert [r["path"] for r in fake.requests] == [f"/bot{TOKEN}/sendPhoto", f"/bot{TOKEN}/sendDocument"]
        photo, doc = _form_fields(fake.requests[0]), _form_fields(fake.requests[1])
        assert photo["chat_id"] == "777" and photo["photo"] == ("snapshot.jpg", b"\xff\xd8jpeg-bytes\xff\xd9")
        assert photo["caption"].startswith("[HIGH] Someone in a watched area\nCamera: Back door")
        assert "Rule: Back door after hours" in photo["caption"]
        assert f"https://app.example/events?event={evt.id}" in photo["caption"]
        assert doc["document"] == (f"clip_{evt.id}.webm", b"\x1aE\xdf\xa3webm-bytes")
        assert doc["reply_to_message_id"] == "501" and doc["disable_notification"] == "true"
        row = AlertDelivery.query.filter_by(event_id=evt.id, status="sent").one()
        assert (row.rule_name, row.provider_ref, row.attempts) == ("Back door after hours", "501", 1)
        assert 0 <= row.latency_s < 30 and row.send_ms > 0
    finally:
        fake.close()


def test_telegram_errors_are_recorded_without_the_token(client, app):
    fake = FakeServer([(429, {"ok": False, "error_code": 429, "description": "Too Many Requests: retry after 3",
                              "parameters": {"retry_after": 3}}),
                       (401, {"ok": False, "error_code": 401, "description": "Unauthorized"})])
    try:
        msg = channels.Message(title="t", body="b")
        busy = channels.send_telegram(fake.url, TOKEN, "1", msg)
        assert (busy.ok, busy.retryable, busy.retry_after) == (False, True, 3.0)
        bad = channels.send_telegram(fake.url, TOKEN, "1", msg)
        assert (bad.ok, bad.retryable, bad.error) == (False, False, "Telegram 401: Unauthorized")
        down = channels.send_telegram("http://127.0.0.1:9", TOKEN, "1", msg, timeout=2)
        assert down.retryable and TOKEN not in (down.error or "") and "AAH" not in (down.error or "")
    finally:
        fake.close()


def test_owner_test_message_reports_what_telegram_said(client, app):
    fake = FakeServer([(400, {"ok": False, "error_code": 400, "description": "Bad Request: chat not found"})])
    try:
        app.config["TELEGRAM_API_BASE"] = fake.url
        h, _, _ = _shop(client, app)
        assert client.put("/api/settings/alerts", headers=h, json={"bot_token": TOKEN, "chat_id": "9",
                                                                   "enabled": True}).status_code == 200
        res = client.post("/api/settings/alerts/test-telegram", headers=h)
        assert res.status_code == 502
        assert res.get_json()["detail"] == "Telegram 400: Bad Request: chat not found"
        assert TOKEN not in res.get_data(as_text=True)
        listing = client.get("/api/alert-channels", headers=h).get_data(as_text=True)
        assert TOKEN not in listing and "bot_token_encrypted" not in listing
    finally:
        fake.close()


# -- email ------------------------------------------------------------------------------------------------------
class FakeSMTP:
    sent: list = []

    def __init__(self, host, port, timeout=None, **kw):
        self.host, self.port, self.log = host, port, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        self.log.append("starttls")

    def login(self, user, password):
        self.log.append(("login", user))

    def send_message(self, msg):
        FakeSMTP.sent.append((self.host, self.port, self.log, msg))
        return {}


def test_email_alert_has_snapshot_and_clip(client, app, monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setattr(channels.smtplib, "SMTP", FakeSMTP)
    app.config.update(SMTP_HOST="smtp.example", SMTP_PORT=587, SMTP_USERNAME="alerts", SMTP_PASSWORD="pw",
                      SMTP_FROM="CamTrack <alerts@example.com>", SMTP_SECURITY="starttls")
    h, org_id, cam = _shop(client, app)
    res = client.put("/api/alert-channels/email", headers=h, json={"to": "Owner@Shop.in, manager@shop.in"})
    assert res.status_code == 200 and res.get_json()["channel"]["ready"] is True
    assert client.put("/api/alert-channels/email", headers=h, json={"to": "not-an-address"}).status_code == 400
    evt = _event_with_evidence(app, org_id, cam)
    alerts.evaluate_event(evt)
    db.session.commit()
    alerts.dispatch_pending()
    (host, port, log, msg), = FakeSMTP.sent
    assert (host, port, log) == ("smtp.example", 587, ["starttls", ("login", "alerts")])
    assert msg["To"] == "manager@shop.in, owner@shop.in" and msg["Subject"] == "[HIGH] Someone in a watched area"
    names = [p.get_filename() for p in msg.iter_attachments()]
    assert names == ["snapshot.jpg", f"clip_{evt.id}.webm"]
    assert AlertDelivery.query.filter_by(event_id=evt.id, channel_type="email").one().status == "sent"


def test_email_channel_waits_for_server_setup(client, app):
    h, _, _ = _shop(client, app)
    client.put("/api/alert-channels/email", headers=h, json={"to": ["a@b.co"]})
    chans = client.get("/api/alert-channels", headers=h).get_json()
    em = next(c for c in chans["channels"] if c["type"] == "email")
    assert em["ready"] is False and "not set up" in em["why_not"] and chans["server"]["email"] is False


# -- web push ---------------------------------------------------------------------------------------------------
def test_web_push_reaches_a_push_service_and_decrypts(client, app):
    fake = FakeServer([(201, {})])
    try:
        vapid = webpush.new_vapid_private_key()
        app.config.update(VAPID_PRIVATE_KEY=vapid, VAPID_SUBJECT="mailto:ops@example.com")
        h, org_id, cam = _shop(client, app)
        assert client.get("/api/push/public-key", headers=h).get_json()["public_key"] == webpush.vapid_public_key(vapid)
        endpoint = "https://push.example/sub/1"
        res = client.post("/api/push/subscriptions", headers=h, json={
            "endpoint": endpoint, "keys": {"p256dh": RFC["ua_public"], "auth": RFC["auth"]}})
        assert res.status_code == 201 and res.get_json()["channel"]["config_json"] == {"browsers": 1}
        ch = AlertChannel.query.filter_by(organization_id=org_id, type="web_push").one()
        ch.config_json = {"subscriptions": [{**ch.config_json["subscriptions"][0], "endpoint": fake.url + "/sub/1"}]}
        db.session.commit()
        evt = _event_with_evidence(app, org_id, cam)
        alerts.evaluate_event(evt)
        db.session.commit()
        alerts.dispatch_pending()
        (req,) = fake.requests
        assert req["headers"]["Content-Encoding"] == "aes128gcm" and req["headers"]["Urgency"] == "high"
        _verify_vapid(req["headers"]["Authorization"], fake.url)
        payload = json.loads(_decrypt(req["body"], RFC["ua_private"], RFC["auth"]))
        assert payload["title"] == "[HIGH] Someone in a watched area" and payload["event_id"] == evt.id
        assert AlertDelivery.query.filter_by(event_id=evt.id, channel_type="web_push").one().status == "sent"
    finally:
        fake.close()


def test_expired_browser_subscription_is_removed(client, app):
    fake = FakeServer([(410, {})])
    try:
        app.config.update(VAPID_PRIVATE_KEY=webpush.new_vapid_private_key(), VAPID_SUBJECT="mailto:a@b.co")
        sub = {"endpoint": fake.url + "/gone", "keys": {"p256dh": RFC["ua_public"], "auth": RFC["auth"]}}
        res = channels.send_web_push(app.config["VAPID_PRIVATE_KEY"], "mailto:a@b.co", [sub],
                                     channels.Message(title="t", body="b"))
        assert not res.ok and res.drop_subscriptions == [fake.url + "/gone"] and not res.retryable
    finally:
        fake.close()


def test_onboarding_test_alert_goes_through_the_log(client, app):
    fake = FakeServer([(200, {"ok": True, "result": {"message_id": 1}})])
    try:
        app.config["TELEGRAM_API_BASE"] = fake.url
        h, org_id, cam = _shop(client, app)
        client.put("/api/settings/alerts", headers=h, json={"bot_token": TOKEN, "chat_id": "9", "enabled": True})
        res = client.post(f"/api/cameras/{cam.id}/test-alert", headers=h).get_json()
        assert res["telegram_sent"] == 1 and res["message"] == "Test alert sent to Telegram."
        assert json.loads(fake.requests[0]["body"])["text"].startswith("CamTrack\nTest alert: Back door is connected")
        assert res["deliveries"][0]["kind"] == "test" and res["deliveries"][0]["status"] == "sent"
    finally:
        fake.close()


def test_b64_helpers_roundtrip():
    raw = bytes(range(40))
    assert webpush.b64url_decode(webpush.b64url_encode(raw)) == raw
    assert base64.urlsafe_b64encode(raw).rstrip(b"=").decode() == webpush.b64url_encode(raw)


def test_find_chat_lists_chats_that_messaged_the_bot(client, app):
    fake = FakeServer([(200, {"ok": True, "result": [
        {"update_id": 1, "message": {"chat": {"id": 5551234, "type": "private", "first_name": "Ravi", "last_name": "K"}}},
        {"update_id": 2, "my_chat_member": {"chat": {"id": -100777, "type": "group", "title": "Shop staff"}}},
        {"update_id": 3, "message": {"chat": {"id": 5551234, "type": "private", "first_name": "Ravi"}}}]}),
                       (200, {"ok": True, "result": []})])
    try:
        app.config["TELEGRAM_API_BASE"] = fake.url
        h, _, _ = _shop(client, app)
        assert client.post("/api/alert-channels/telegram/find-chat", headers=h).status_code == 400  # no token yet
        client.put("/api/settings/alerts", headers=h, json={"bot_token": TOKEN})
        res = client.post("/api/alert-channels/telegram/find-chat", headers=h).get_json()
        assert fake.requests[0]["path"] == f"/bot{TOKEN}/getUpdates?timeout=0&limit=100"
        assert res["chats"] == [{"chat_id": "5551234", "name": "Ravi", "type": "private"},
                                {"chat_id": "-100777", "name": "Shop staff", "type": "group"}]
        empty = client.post("/api/alert-channels/telegram/find-chat", headers=h).get_json()
        assert empty["chats"] == [] and "press Start" in empty["hint"]
    finally:
        fake.close()
