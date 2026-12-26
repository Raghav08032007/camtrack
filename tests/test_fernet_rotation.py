"""Key rotation re-encrypts DB secrets and .enc files, is idempotent, and changes nothing on error."""

from pathlib import Path

import pytest
from cryptography.fernet import Fernet, InvalidToken

from backend.app.extensions import db
from backend.app.key_rotation import replace_env_key, rotate_keys
from backend.app.models import AlertChannel, Camera, EdgeAgent, EdgeCommand, Organization, Site, User, WebhookEndpoint
from edge_core.crypto import decrypt_secret, encrypt_secret


def _seed(app, key):
    org = Organization(name="Rot Org")
    db.session.add(org)
    db.session.flush()
    site = Site(organization_id=org.id, name="Shop")
    db.session.add(site)
    db.session.flush()
    agent = EdgeAgent(organization_id=org.id, site_id=site.id, name="box", api_key_hash="h" * 64)
    db.session.add(agent)
    db.session.flush()
    cam = Camera(organization_id=org.id, site_id=site.id, name="Door",
                 rtsp_url_encrypted=encrypt_secret("rtsp://u:p@10.0.0.2/stream1", key), rtsp_url_masked="x")
    ch = AlertChannel(organization_id=org.id, type="telegram", enabled=True,
                      config_json={"chat_id": "1", "bot_token_encrypted": encrypt_secret("123:ABC", key)})
    cmd = EdgeCommand(organization_id=org.id, edge_agent_id=agent.id, kind="probe", status="done",
                      result_secret_encrypted=encrypt_secret("rtsp://u:p@10.0.0.3/s", key))
    hook = WebhookEndpoint(organization_id=org.id, url="https://example.com/hook", event_types=[], min_severity="low",
                           active=True, secret_encrypted=encrypt_secret("whsec_original", key))
    u_new = User(organization_id=org.id, email="mfa-new@example.com", name="A", password_hash="x", role="owner",
                 mfa_enabled=True, mfa_secret=encrypt_secret("JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP", key))
    u_old = User(organization_id=org.id, email="mfa-old@example.com", name="B", password_hash="x", role="manager",
                 mfa_enabled=True, mfa_secret="KRSXG5CTMVRXEZLUKRSXG5CTMVRXEZLU")  # stored in plain text before Phase 12
    db.session.add_all([cam, ch, cmd, hook, u_new, u_old])
    db.session.commit()
    storage = Path(app.config["STORAGE_DIR"]) / "org_1" / "e2ee"
    storage.mkdir(parents=True, exist_ok=True)
    (storage / "evt.jpg.enc").write_bytes(Fernet(key.encode()).encrypt(b"jpeg-bytes"))
    return cam.id, ch.id, cmd.id, storage / "evt.jpg.enc"


def test_rotation_reencrypts_everything_and_is_idempotent(app):
    old = app.config["FERNET_KEY"]
    new = Fernet.generate_key().decode()
    cam_id, ch_id, cmd_id, enc_file = _seed(app, old)

    dry = rotate_keys(old, new, app.config["STORAGE_DIR"], apply=False)
    assert dry["applied"] is False and dry["cameras"] == 1 and dry["files"] == 1
    assert decrypt_secret(db.session.get(Camera, cam_id).rtsp_url_encrypted, old)  # untouched

    rep = rotate_keys(old, new, app.config["STORAGE_DIR"], apply=True)
    assert rep == {"cameras": 1, "telegram_tokens": 1, "edge_commands": 1, "webhook_secrets": 1, "mfa_secrets": 2,
                   "files": 1, "errors": [], "applied": True}
    assert decrypt_secret(WebhookEndpoint.query.one().secret_encrypted, new) == "whsec_original"
    secrets = {u.email: decrypt_secret(u.mfa_secret, new) for u in User.query.all()}
    assert secrets == {"mfa-new@example.com": "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP", "mfa-old@example.com": "KRSXG5CTMVRXEZLUKRSXG5CTMVRXEZLU"}
    db.session.expire_all()
    cam = db.session.get(Camera, cam_id)
    assert decrypt_secret(cam.rtsp_url_encrypted, new) == "rtsp://u:p@10.0.0.2/stream1"
    with pytest.raises(ValueError):
        decrypt_secret(cam.rtsp_url_encrypted, old)
    assert decrypt_secret(db.session.get(AlertChannel, ch_id).config_json["bot_token_encrypted"], new) == "123:ABC"
    assert decrypt_secret(db.session.get(EdgeCommand, cmd_id).result_secret_encrypted, new).endswith("/s")
    assert Fernet(new.encode()).decrypt(enc_file.read_bytes()) == b"jpeg-bytes"
    with pytest.raises(InvalidToken):
        Fernet(old.encode()).decrypt(enc_file.read_bytes())

    again = rotate_keys(old, new, app.config["STORAGE_DIR"], apply=True)  # interrupted-run recovery
    assert again["errors"] == [] and again["cameras"] == 1


def test_rotation_changes_nothing_when_a_value_cannot_be_decrypted(app, tmp_path):
    old = app.config["FERNET_KEY"]
    cam_id, _, _, enc_file = _seed(app, old)
    foreign = Fernet.generate_key().decode()
    enc_file.write_bytes(Fernet(foreign.encode()).encrypt(b"x"))  # encrypted with an unknown key
    rep = rotate_keys(old, Fernet.generate_key().decode(), app.config["STORAGE_DIR"], apply=True)
    assert rep["applied"] is False and rep["errors"]
    db.session.expire_all()
    assert decrypt_secret(db.session.get(Camera, cam_id).rtsp_url_encrypted, old)
    assert not list(enc_file.parent.glob("*.rotating"))

    env = tmp_path / ".env"
    env.write_text("A=1\nFERNET_KEY=old\nB=2\n", encoding="utf-8")
    replace_env_key(str(env), "newkey")
    assert env.read_text(encoding="utf-8") == "A=1\nFERNET_KEY=newkey\nB=2\n"


def test_the_app_keeps_working_after_rotation(app, client):
    """End to end: rotate, switch the app to the new key, and use a camera address, a webhook and an MFA sign-in."""
    import time

    import pyotp
    from werkzeug.security import generate_password_hash

    from backend.app import webhooks

    old = app.config["FERNET_KEY"]
    new = Fernet.generate_key().decode()
    cam_id, *_ = _seed(app, old)
    user = User.query.filter_by(email="mfa-old@example.com").one()
    user.password_hash = generate_password_hash("password123")
    db.session.commit()

    assert rotate_keys(old, new, app.config["STORAGE_DIR"], apply=True)["applied"] is True
    app.config["FERNET_KEY"] = new
    db.session.expire_all()

    assert decrypt_secret(db.session.get(Camera, cam_id).rtsp_url_encrypted, new).startswith("rtsp://u:p@")
    sent = []
    row = webhooks.WebhookDelivery(organization_id=user.organization_id, endpoint_id=WebhookEndpoint.query.one().id,
                                   kind="test", status="pending", attempts=0)
    db.session.add(row)
    db.session.commit()
    webhooks.attempt(row, sender=lambda url, body, headers: sent.append((body, headers)) or (200, None))
    body, headers = sent[0]
    assert webhooks.verify_signature("whsec_original", body, headers["X-CamTrack-Signature"])

    login = client.post("/api/auth/login", json={"email": "mfa-old@example.com", "password": "password123"}).get_json()
    code = pyotp.TOTP("KRSXG5CTMVRXEZLUKRSXG5CTMVRXEZLU").at(time.time())
    done = client.post("/api/auth/mfa/verify", json={"mfa_token": login["mfa_token"], "otp_code": code})
    assert done.status_code == 200 and "access_token" in done.get_json()
