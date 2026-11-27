"""Phase 15 tests: Access Control, Tally XML & Petpooja POS Sync, Human Verification Queue, Case Investigation."""

import json
import tempfile

import pytest
from cryptography.fernet import Fernet

from backend.app import create_app
from backend.app.extensions import db as _db
from backend.app.models import Camera, Event


@pytest.fixture()
def app():
    key = Fernet.generate_key().decode()
    with tempfile.TemporaryDirectory() as tmp_dir:
        cfg = {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "FERNET_KEY": key,
            "JWT_SECRET_KEY": "camtrack-dev-jwt-secret-key-at-least-32-bytes",
            "ENABLE_SCHEDULER": False,
            "STORAGE_DIR": tmp_dir,
        }
        application = create_app(cfg)
        with application.app_context():
            _db.create_all()
            yield application


@pytest.fixture()
def client(app):
    return app.test_client()


def _register_and_login(client, suffix="15"):
    client.post("/api/auth/register", json={
        "organization_name": f"Phase15 Org {suffix}",
        "name": "Owner",
        "email": f"owner15{suffix}@test.com",
        "password": "password123",
        "business_type": "restaurant",
    })
    r = client.post("/api/auth/login", json={
        "email": f"owner15{suffix}@test.com",
        "password": "password123",
    })
    return json.loads(r.data)["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_tally_xml_and_petpooja_pos_sync(client):
    token = _register_and_login(client, "pos")

    tally_xml = """<ENVELOPE><BODY><DATA><TALLYMESSAGE>
      <VOUCHER VCHTYPE="Sales">
        <VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>
        <VOUCHERNUMBER>INV-101</VOUCHERNUMBER>
        <ISCANCELLED>Yes</ISCANCELLED>
        <AMOUNT>-1250.00</AMOUNT>
        <NARRATION>Cancelled after cash received</NARRATION>
      </VOUCHER>
    </TALLYMESSAGE></DATA></BODY></ENVELOPE>"""

    t_res = client.post("/api/pos/tally-xml", headers=_auth(token), json={"xml_text": tally_xml})
    assert t_res.status_code == 201
    t_body = json.loads(t_res.data)
    assert t_body["imported_count"] == 1
    assert t_body["exceptions"][0]["exception_type"] == "void"

    p_res = client.post(
        "/api/pos/petpooja-webhook",
        headers=_auth(token),
        json={"orderID": "ORD-55", "status": "cancelled", "total": 840.0, "reason": "Wrong item"},
    )
    assert p_res.status_code == 201
    p_body = json.loads(p_res.data)
    assert p_body["recorded"] is True
    assert p_body["exception"]["exception_type"] == "void"


def test_access_control_verification_queue_and_case_summary(client):
    t1 = _register_and_login(client, "ac1")
    t2 = _register_and_login(client, "ac2")

    s1 = json.loads(client.post("/api/sites", headers=_auth(t1), json={"name": "HQ"}).data)["id"]
    c1 = json.loads(client.post("/api/cameras", headers=_auth(t1), json={"site_id": s1, "name": "Server Room", "rtsp_url": "rtsp://192.168.1.91:554/s1"}).data)["id"]

    ac_res = client.post(
        "/api/access-control/event",
        headers=_auth(t1),
        json={"camera_id": c1, "door_event": "door_forced_open", "door_name": "Vault Door"},
    )
    assert ac_res.status_code == 201
    evt_id = json.loads(ac_res.data)["event_id"]

    # Should appear in human verification queue
    q_res = client.get("/api/alerts/verification-queue", headers=_auth(t1))
    assert q_res.status_code == 200
    assert json.loads(q_res.data)["pending_count"] >= 1

    v_res = client.post(f"/api/alerts/{evt_id}/verify", headers=_auth(t1), json={"verdict": "confirmed"})
    assert v_res.status_code == 200
    assert json.loads(v_res.data)["escalate_to_owner"] is True

    # Create case and fetch autonomous investigation summary
    case_res = client.post("/api/cases", headers=_auth(t1), json={"event_id": evt_id, "priority": "high"})
    case_id = json.loads(case_res.data)["case"]["id"]

    sum_res = client.get(f"/api/cases/{case_id}/investigation-summary", headers=_auth(t1))
    assert sum_res.status_code == 200
    assert "Vault" in json.dumps(json.loads(sum_res.data)) or "executive_summary" in json.loads(sum_res.data)

    # Cross-org isolation
    assert client.get(f"/api/cases/{case_id}/investigation-summary", headers=_auth(t2)).status_code == 404
