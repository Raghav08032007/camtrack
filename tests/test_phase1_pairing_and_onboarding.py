"""Phase 1 tests: one-code edge pairing lifecycle, rate limiting, tenant isolation & error classifier."""
from datetime import datetime, timedelta, timezone

from backend.app import edge_routes
from backend.app.extensions import db
from backend.app.models import PairingCode
from edge_core.onboarding_errors import classify_camera_error


def _register(client, email):
    res = client.post(
        "/api/auth/register",
        json={"organization_name": email, "name": "Owner", "email": email, "password": "password123"},
    )
    assert res.status_code == 201
    return res.get_json()


def test_pairing_code_lifecycle_and_negative_cases(client):
    edge_routes._PAIR_ATTEMPTS.clear()
    reg1 = _register(client, "pair-org1@example.com")
    reg2 = _register(client, "pair-org2@example.com")
    h1 = {"Authorization": f"Bearer {reg1['access_token']}"}
    h2 = {"Authorization": f"Bearer {reg2['access_token']}"}

    site = client.post("/api/sites", headers=h1, json={"name": "Main Shop"}).get_json()
    site_id = site["id"]

    # Tenant isolation: org 2 cannot issue a pairing code for org 1's site
    iso = client.post(f"/api/sites/{site_id}/pairing-code", headers=h2, json={})
    assert iso.status_code == 404

    # Issue single-use 6-char code
    issued = client.post(f"/api/sites/{site_id}/pairing-code", headers=h1, json={})
    assert issued.status_code == 201
    body = issued.get_json()
    code = body["code"]
    assert len(code) == 6
    assert body["expires_in_seconds"] == 900
    assert code in body["qr_payload"]

    # Plaintext code must NOT be stored in DB
    stored = PairingCode.query.filter_by(site_id=site_id).first()
    assert stored is not None
    assert stored.code_hash != code

    # Invalid format -> 400
    bad_fmt = client.post("/api/edge/pair", json={"code": "12"})
    assert bad_fmt.status_code == 400
    assert bad_fmt.get_json()["error_code"] == "INVALID_FORMAT"

    # Wrong code -> 401
    wrong = client.post("/api/edge/pair", json={"code": "ZZZZZZ"})
    assert wrong.status_code == 401
    assert wrong.get_json()["error_code"] == "INVALID_CODE"

    # Valid pairing -> 201 with revocable api_key
    paired = client.post("/api/edge/pair", json={"code": code.lower(), "agent_name": "Counter PC"})
    assert paired.status_code == 201
    p_data = paired.get_json()
    assert p_data["site_id"] == site_id
    assert p_data["api_key"].startswith("ct_")

    # Reused code -> 410
    reused = client.post("/api/edge/pair", json={"code": code})
    assert reused.status_code == 410
    assert reused.get_json()["error_code"] == "CODE_ALREADY_USED"

    # Expired code -> 410
    issued2 = client.post(f"/api/sites/{site_id}/pairing-code", headers=h1, json={}).get_json()
    rec2 = PairingCode.query.filter_by(code_hash=edge_routes.hash_api_key(issued2["code"])).first()
    rec2.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
    db.session.commit()
    expired = client.post("/api/edge/pair", json={"code": issued2["code"]})
    assert expired.status_code == 410
    assert expired.get_json()["error_code"] == "CODE_EXPIRED"

    # Brute-force rate limit -> 429 after 10 attempts from same IP
    for _ in range(10):
        res = client.post("/api/edge/pair", json={"code": "ZZZZZZ"})
        if res.status_code == 429:
            break
    assert res.status_code == 429
    assert res.get_json()["error_code"] == "RATE_LIMITED"


def test_camera_error_classifier_returns_actionable_fix_steps():
    assert classify_camera_error("401 Unauthorized")["error_code"] == "wrong_password"
    assert classify_camera_error("Connection timed out")["error_code"] == "unreachable_device"
    assert classify_camera_error("404 Stream Not Found")["error_code"] == "unknown_stream_path"
    assert classify_camera_error("edge agent offline")["error_code"] == "agent_offline"
    assert classify_camera_error("ok", brightness=10)["error_code"] == "low_quality"
