"""Phase 5 tests: WhatsApp feature flag, Razorpay HMAC webhook, Web Push, and integration status."""
import hashlib
import hmac
import json


def _register(client, email):
    res = client.post(
        "/api/auth/register",
        json={"organization_name": email, "name": "Owner", "email": email, "password": "password123"},
    )
    assert res.status_code == 201
    return res.get_json()


def test_whatsapp_feature_flag_and_status(client, monkeypatch):
    reg = _register(client, "phase5-wa@example.com")
    h = {"Authorization": f"Bearer {reg['access_token']}"}

    # Disabled by default -> 403
    monkeypatch.delenv("ENABLE_WHATSAPP_CLOUD_API", raising=False)
    r_disabled = client.post(
        "/api/integrations/whatsapp-send",
        headers=h,
        json={"to": "+919876543210", "message": "Hello"},
    )
    assert r_disabled.status_code == 403
    assert r_disabled.get_json()["feature_enabled"] is False

    # Enabled without credentials -> 400
    monkeypatch.setenv("ENABLE_WHATSAPP_CLOUD_API", "true")
    monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
    monkeypatch.delenv("WHATSAPP_PHONE_ID", raising=False)
    r_nocreds = client.post(
        "/api/integrations/whatsapp-send",
        headers=h,
        json={"to": "+919876543210", "message": "Hello"},
    )
    assert r_nocreds.status_code == 400
    assert r_nocreds.get_json()["feature_enabled"] is True

    # Status endpoint reports booleans only (never secrets)
    st = client.get("/api/integrations/status", headers=h)
    assert st.status_code == 200
    st_json = st.get_json()
    assert st_json["whatsapp"]["feature_enabled"] is True
    assert st_json["whatsapp"]["credentials_configured"] is False


def test_razorpay_webhook_hmac_verification_and_tier_sync(client, monkeypatch):
    reg = _register(client, "phase5-rzp@example.com")
    h = {"Authorization": f"Bearer {reg['access_token']}"}
    org_id = reg["user"]["organization_id"]

    # Unconfigured secret -> 503
    monkeypatch.delenv("RAZORPAY_WEBHOOK_SECRET", raising=False)
    r503 = client.post("/api/billing/razorpay/webhook", json={"event": "subscription.activated"})
    assert r503.status_code == 503

    secret = "rzp_sandbox_secret_123"
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", secret)

    def sign(body_bytes: bytes) -> str:
        return hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()

    # Invalid signature -> 401
    bad_body = json.dumps({"event": "subscription.activated"}).encode("utf-8")
    r401 = client.post(
        "/api/billing/razorpay/webhook",
        data=bad_body,
        content_type="application/json",
        headers={"X-Razorpay-Signature": "deadbeef"},
    )
    assert r401.status_code == 401

    # Valid subscription.activated -> upgrades org to chain
    act_body = json.dumps({
        "event": "subscription.activated",
        "payload": {"subscription": {"entity": {"notes": {"organization_id": org_id, "plan_id": "chain"}}}},
    }).encode("utf-8")
    r_act = client.post(
        "/api/billing/razorpay/webhook",
        data=act_body,
        content_type="application/json",
        headers={"X-Razorpay-Signature": sign(act_body)},
    )
    assert r_act.status_code == 200
    assert r_act.get_json()["subscription_tier"] == "chain"

    # Verify via /api/integrations/status
    assert client.get("/api/integrations/status", headers=h).get_json()["razorpay"]["subscription_tier"] == "chain"

    # Valid subscription.cancelled -> downgrades org to free
    can_body = json.dumps({
        "event": "subscription.cancelled",
        "payload": {"subscription": {"entity": {"notes": {"organization_id": org_id}}}},
    }).encode("utf-8")
    r_can = client.post(
        "/api/billing/razorpay/webhook",
        data=can_body,
        content_type="application/json",
        headers={"X-Razorpay-Signature": sign(can_body)},
    )
    assert r_can.status_code == 200
    assert r_can.get_json()["subscription_tier"] == "free"


def test_web_push_subscribe_unsubscribe_and_telegram_test_guard(client):
    reg = _register(client, "phase5-push@example.com")
    h = {"Authorization": f"Bearer {reg['access_token']}"}

    # Invalid endpoint, and keys no browser would send, rejected
    fake = client.post("/api/settings/alerts/web-push", headers=h,
                       json={"endpoint": "https://push.camtrack.local/sub/x", "keys": {"p256dh": "k1", "auth": "a1"}})
    assert fake.status_code == 400
    bad = client.post("/api/settings/alerts/web-push", headers=h, json={"endpoint": "http://insecure.local"})
    assert bad.status_code == 400

    # Subscribe HTTPS endpoint
    sub = client.post(
        "/api/settings/alerts/web-push",
        headers=h,
        json={"endpoint": "https://push.camtrack.local/sub/abc", "keys": {  # keys shaped like a browser's (RFC 8291 example)
            "p256dh": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
            "auth": "BTBZMqHH6r4Tts7J_aSIgg"}},
    )
    assert sub.status_code == 201
    assert client.get("/api/integrations/status", headers=h).get_json()["web_push"]["enabled"] is True

    # Unsubscribe
    unsub = client.delete("/api/settings/alerts/web-push", headers=h)
    assert unsub.status_code == 200
    assert client.get("/api/integrations/status", headers=h).get_json()["web_push"]["enabled"] is False

    # Test telegram without saved credentials returns clean 400
    tg = client.post("/api/settings/alerts/test-telegram", headers=h, json={})
    assert tg.status_code == 400
