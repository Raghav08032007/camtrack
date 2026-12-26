"""Phase 1 API contract tests: command channel, add-from-probe, relocation, health events,
site offline alert, test alert, per-site pairing limit, tenant isolation."""

import json
from datetime import timedelta

from backend.app import edge_routes
from backend.app.extensions import db
from backend.app.models import Camera, EdgeAgent, EdgeCommand, Event
from backend.app.scheduler import alert_offline_sites, utcnow

SECRET_URL = "rtsp://admin:Sup3r%40Secret@192.168.1.64:554/Streaming/Channels/101"


def _register(client, email):
    res = client.post("/api/auth/register", json={"organization_name": email, "name": "Owner", "email": email, "password": "password123"})
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def _paired(client, email):
    edge_routes._PAIR_ATTEMPTS.clear()
    h = _register(client, email)
    site = client.post("/api/sites", headers=h, json={"name": "Shop"}).get_json()
    code = client.post(f"/api/sites/{site['id']}/pairing-code", headers=h, json={}).get_json()["code"]
    paired = client.post("/api/edge/pair", json={"code": code, "agent_name": "Shop PC"}).get_json()
    return h, site, paired["agent_id"], {"X-API-Key": paired["api_key"]}


def test_probe_command_round_trip_keeps_password_out_of_browser_responses(client, app):
    h, site, agent_id, ak = _paired(client, "cmd1@example.com")

    # Agent has not checked in yet -> clear AGENT_OFFLINE error
    offline = client.post(f"/api/edge-agents/{agent_id}/commands", headers=h, json={"kind": "discover"})
    assert offline.status_code == 409 and offline.get_json()["reason_code"] == "AGENT_OFFLINE"

    assert client.post("/api/edge/heartbeat", headers=ak, json={"cameras": []}).status_code == 200
    bad = client.post(f"/api/edge-agents/{agent_id}/commands", headers=h, json={"kind": "probe", "payload": {"ip": "8.8.8.8"}})
    assert bad.status_code == 400

    created = client.post(f"/api/edge-agents/{agent_id}/commands", headers=h, json={
        "kind": "probe", "payload": {"ip": "192.168.1.64", "username": "admin", "password": "Sup3r@Secret", "mac": "44:19:b6:11:22:33"}})
    assert created.status_code == 202
    cmd_id = created.get_json()["id"]
    stored = db.session.get(EdgeCommand, cmd_id)
    assert "Sup3r@Secret" not in (stored.payload_encrypted or "")

    polled = client.get("/api/edge/commands", headers=ak).get_json()["commands"]
    assert polled[0]["payload"]["password"] == "Sup3r@Secret"
    assert client.get("/api/edge/commands", headers=ak).get_json()["commands"] == []  # picked once

    result = {"ok": True, "path": "/Streaming/Channels/101", "brand": "hikvision", "mac": "44:19:b6:11:22:33",
              "verification": {"ok": True, "resolution": "1920x1080", "fps": 25.0}, "rtsp_url": "rtsp://leak"}
    assert client.post(f"/api/edge/commands/{cmd_id}/result", headers=ak, json={"ok": True, "result": result, "rtsp_url": SECRET_URL}).status_code == 200
    db.session.expire_all()
    assert db.session.get(EdgeCommand, cmd_id).payload_encrypted is None  # credentials wiped

    seen = client.get(f"/api/edge-agents/{agent_id}/commands/{cmd_id}", headers=h)
    text = json.dumps(seen.get_json())
    assert seen.get_json()["status"] == "done"
    assert "Sup3r" not in text and "rtsp://leak" not in text and "****" in text

    cam = client.post(f"/api/sites/{site['id']}/cameras/from-probe", headers=h, json={"command_id": cmd_id, "name": "Counter"})
    assert cam.status_code == 201
    body = cam.get_json()
    assert body["mac_address"] == "44:19:b6:11:22:33" and body["stream_path"] == "/Streaming/Channels/101"
    assert "Sup3r" not in json.dumps(body)
    again = client.post(f"/api/sites/{site['id']}/cameras/from-probe", headers=h, json={"command_id": cmd_id, "name": "Dup"})
    assert again.status_code == 409  # stream secret is single-use

    # Agent config carries the real URL and identity for self-healing
    cfg = client.get("/api/edge/config", headers=ak).get_json()["cameras"][0]
    assert cfg["rtsp_url"] == SECRET_URL and cfg["mac_address"] == "44:19:b6:11:22:33"


def test_commands_are_tenant_isolated_and_expire_when_agent_never_picks_up(client):
    h1, _, agent1, ak1 = _paired(client, "iso1@example.com")
    h2, _, _, _ = _paired(client, "iso2@example.com")
    client.post("/api/edge/heartbeat", headers=ak1, json={"cameras": []})
    cmd = client.post(f"/api/edge-agents/{agent1}/commands", headers=h1, json={"kind": "discover"}).get_json()
    assert client.post(f"/api/edge-agents/{agent1}/commands", headers=h2, json={"kind": "discover"}).status_code == 404
    assert client.get(f"/api/edge-agents/{agent1}/commands/{cmd['id']}", headers=h2).status_code == 404

    row = db.session.get(EdgeCommand, cmd["id"])
    row.created_at = utcnow() - timedelta(minutes=5)
    db.session.commit()
    res = client.get(f"/api/edge-agents/{agent1}/commands/{cmd['id']}", headers=h1).get_json()
    assert res["status"] == "expired" and res["result"]["reason_code"] == "AGENT_OFFLINE"


def test_relocate_requires_matching_identity_and_private_ip(client):
    h, site, agent_id, ak = _paired(client, "reloc@example.com")
    from edge_core.crypto import encrypt_secret
    cam = Camera(organization_id=db.session.get(EdgeAgent, agent_id).organization_id, site_id=site["id"], edge_agent_id=agent_id,
                 name="Door", rtsp_url_encrypted=encrypt_secret(SECRET_URL, client.application.config["FERNET_KEY"]),
                 rtsp_url_masked="x", mac_address="44:19:b6:11:22:33")
    db.session.add(cam)
    db.session.commit()
    url = f"/api/edge/cameras/{cam.id}/relocate"
    assert client.post(url, headers=ak, json={"new_ip": "192.168.1.90", "mac": "00:11:22:33:44:55"}).status_code == 409
    assert client.post(url, headers=ak, json={"new_ip": "52.1.2.3", "mac": "44:19:b6:11:22:33"}).status_code == 400
    ok = client.post(url, headers=ak, json={"new_ip": "192.168.1.90", "mac": "44:19:B6:11:22:33"})
    assert ok.status_code == 200
    cfg = client.get("/api/edge/config", headers=ak).get_json()["cameras"][0]
    assert cfg["rtsp_url"] == SECRET_URL.replace("192.168.1.64", "192.168.1.90")


def test_heartbeat_health_change_creates_one_event_and_site_offline_alert_once(client, app):
    h, site, agent_id, ak = _paired(client, "health@example.com")
    from edge_core.crypto import encrypt_secret
    org_id = db.session.get(EdgeAgent, agent_id).organization_id
    cam = Camera(organization_id=org_id, site_id=site["id"], edge_agent_id=agent_id, name="Till",
                 rtsp_url_encrypted=encrypt_secret(SECRET_URL, app.config["FERNET_KEY"]), rtsp_url_masked="x")
    db.session.add(cam)
    db.session.commit()
    hb = {"cameras": [{"camera_id": cam.id, "status": "online", "health_state": "dark", "health_metrics": {"brightness": 12.0}}]}
    client.post("/api/edge/heartbeat", headers=ak, json=hb)
    client.post("/api/edge/heartbeat", headers=ak, json=hb)
    events = Event.query.filter_by(camera_id=cam.id, type="camera_health").all()
    assert len(events) == 1 and events[0].meta_json["health_state"] == "dark"
    assert client.get(f"/api/cameras/{cam.id}", headers=h).get_json()["health_state"] == "dark"

    agent = db.session.get(EdgeAgent, agent_id)
    agent.last_heartbeat_at = utcnow() - timedelta(minutes=10)
    db.session.commit()
    assert alert_offline_sites(app) == 1
    assert alert_offline_sites(app) == 0  # alert once
    listed = client.get("/api/edge-agents", headers=h).get_json()["edge_agents"][0]
    assert listed["online"] is False and listed["offline_since"]
    client.post("/api/edge/heartbeat", headers=ak, json={"cameras": []})
    db.session.expire_all()
    assert db.session.get(EdgeAgent, agent_id).offline_alerted_at is None


def test_test_alert_without_telegram_is_honest(client, app):
    h, site, agent_id, ak = _paired(client, "testalert@example.com")
    from edge_core.crypto import encrypt_secret
    cam = Camera(organization_id=db.session.get(EdgeAgent, agent_id).organization_id, site_id=site["id"], name="Gate",
                 rtsp_url_encrypted=encrypt_secret(SECRET_URL, app.config["FERNET_KEY"]), rtsp_url_masked="x")
    db.session.add(cam)
    db.session.commit()
    res = client.post(f"/api/cameras/{cam.id}/test-alert", headers=h).get_json()
    assert res["telegram_sent"] == 0 and "Connect Telegram" in res["message"]
    assert Event.query.filter_by(id=res["event_id"], type="test_alert").first() is not None


def test_pairing_codes_rate_limited_per_site(client):
    h = _register(client, "ratesite@example.com")
    site = client.post("/api/sites", headers=h, json={"name": "Shop"}).get_json()
    codes = [client.post(f"/api/sites/{site['id']}/pairing-code", headers=h, json={}).status_code for _ in range(6)]
    assert codes[:5] == [201] * 5 and codes[5] == 429


def test_config_fingerprint_lets_the_agent_reload_as_soon_as_cameras_change(client):
    h, site, agent_id, ak = _paired(client, "rev@example.com")
    first = client.get("/api/edge/commands", headers=ak).get_json()
    assert first["commands"] == [] and len(first["config_rev"]) == 16
    assert client.get("/api/edge/commands", headers=ak).get_json()["config_rev"] == first["config_rev"]  # stable
    assert client.get("/api/edge/config", headers=ak).get_json()["config_rev"] == first["config_rev"]  # same as /config

    from edge_core.crypto import encrypt_secret
    cam = Camera(organization_id=db.session.get(EdgeAgent, agent_id).organization_id, site_id=site["id"], edge_agent_id=agent_id,
                 name="Door", rtsp_url_encrypted=encrypt_secret(SECRET_URL, client.application.config["FERNET_KEY"]), rtsp_url_masked="x")
    db.session.add(cam)
    db.session.commit()
    added = client.get("/api/edge/commands", headers=ak).get_json()
    assert added["config_rev"] != first["config_rev"]
    assert client.get("/api/edge/config", headers=ak).get_json()["config_rev"] == added["config_rev"]
    assert "Sup3r" not in json.dumps(added)  # the fingerprint never carries the password

    # A heartbeat changes status, not what the agent should run: no reload
    assert client.post("/api/edge/heartbeat", headers=ak, json={"cameras": [{"camera_id": cam.id, "status": "online"}]}).status_code == 200
    assert client.get("/api/edge/commands", headers=ak).get_json()["config_rev"] == added["config_rev"]

    cam.name = "Front door"
    db.session.commit()
    renamed = client.get("/api/edge/commands", headers=ak).get_json()["config_rev"]
    assert renamed not in (first["config_rev"], added["config_rev"])
    db.session.delete(cam)
    db.session.commit()
    assert client.get("/api/edge/commands", headers=ak).get_json()["config_rev"] == first["config_rev"]


def test_sqlite_file_database_lets_reads_run_during_writes_and_waits_for_locks(tmp_path):
    from cryptography.fernet import Fernet
    from sqlalchemy import text
    from backend.app import create_app

    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'e2e.db').as_posix()}",
                      "FERNET_KEY": Fernet.generate_key().decode(), "JWT_SECRET_KEY": "k" * 40,
                      "STORAGE_DIR": str(tmp_path / "storage"), "ENABLE_SCHEDULER": False})
    with app.app_context():
        assert db.session.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert db.session.execute(text("PRAGMA busy_timeout")).scalar() == 30000
        db.session.remove()
        db.engine.dispose()
